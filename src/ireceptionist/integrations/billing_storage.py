"""Usage metering, tenant subscription plans, and quota enforcement storage."""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from ireceptionist.integrations.pg_pool import pg_connection, pg_pipeline

PlanCode = Literal["pilot", "starter", "growth", "enterprise"]
BillingCycle = Literal["monthly", "annual"]
SubscriptionStatus = Literal["trialing", "active", "past_due", "paused", "cancelled"]
OveragePolicy = Literal["auto_overage", "failover_cap"]
MetricType = Literal["voice_minute", "whatsapp_msg", "sms_msg", "did_addon"]

CostCategory = Literal[
    "telephony_did_rental",
    "inbound_voice",
    "outbound_voice",
    "stt",
    "llm",
    "tts",
    "voice_cloning",
    "livekit",
    "whatsapp",
    "sms",
    "hosting",
    "database",
    "payment_processing",
    "support",
    "onboarding",
    "sales_cac",
]
CostSource = Literal["invoice_reconciled", "rate_card_estimate"]
ApiBillingCycle = Literal["monthly", "annual", "usage_prepaid", "pay_as_you_go"]
ApiSubscriptionStatus = Literal["active", "trial", "paused", "cancelled"]
CurrencyCode = Literal["INR", "USD"]

PLAN_CATALOG: dict[str, dict[str, Any]] = {
    "pilot": {
        "name": "14-Day Guided Pilot",
        "monthly_price_inr": 999,
        "annual_monthly_inr": 999,
        "included_voice_minutes": 100,
        "included_notifications": 50,
        "included_dids": 1,
        "did_addon_monthly_inr": 250.0,
        "overage_rate_inr": 14.0,
        "whatsapp_overage_inr": 0.50,
        "sms_overage_inr": 0.35,
    },
    "starter": {
        "name": "Starter",
        "monthly_price_inr": 4999,
        "annual_monthly_inr": 3999,
        "included_voice_minutes": 400,
        "included_notifications": 150,
        "included_dids": 1,
        "did_addon_monthly_inr": 250.0,
        "overage_rate_inr": 14.0,
        "whatsapp_overage_inr": 0.50,
        "sms_overage_inr": 0.35,
    },
    "growth": {
        "name": "Growth",
        "monthly_price_inr": 12999,
        "annual_monthly_inr": 10399,
        "included_voice_minutes": 1500,
        "included_notifications": 1000,
        "included_dids": 3,
        "did_addon_monthly_inr": 200.0,
        "overage_rate_inr": 11.0,
        "whatsapp_overage_inr": 0.40,
        "sms_overage_inr": 0.30,
    },
    "enterprise": {
        "name": "Enterprise",
        "monthly_price_inr": 29999,
        "annual_monthly_inr": 23999,
        "included_voice_minutes": 4500,
        "included_notifications": 5000,
        "included_dids": 10,
        "did_addon_monthly_inr": 150.0,
        "overage_rate_inr": 9.0,
        "whatsapp_overage_inr": 0.30,
        "sms_overage_inr": 0.25,
    },
}

_ESTIMATED_COGS_PER_MIN_INR = 2.80

_SQLITE_BILLING_DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS tenant_subscriptions (
    client_id TEXT PRIMARY KEY,
    plan_code TEXT NOT NULL DEFAULT 'growth',
    billing_cycle TEXT NOT NULL DEFAULT 'monthly',
    status TEXT NOT NULL DEFAULT 'trialing',
    included_voice_minutes INTEGER NOT NULL DEFAULT 1500,
    included_notifications INTEGER NOT NULL DEFAULT 1000,
    overage_policy TEXT NOT NULL DEFAULT 'auto_overage',
    cashfree_customer_id TEXT NOT NULL DEFAULT '',
    cashfree_order_id TEXT NOT NULL DEFAULT '',
    gstin TEXT NOT NULL DEFAULT '',
    billing_email TEXT NOT NULL DEFAULT '',
    current_period_start TEXT NOT NULL,
    current_period_end TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usage_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id TEXT NOT NULL,
    metric_type TEXT NOT NULL,
    quantity REAL NOT NULL,
    unit_rate_inr REAL NOT NULL DEFAULT 0,
    amount_inr REAL NOT NULL DEFAULT 0,
    idempotency_key TEXT NOT NULL UNIQUE,
    metadata TEXT NOT NULL DEFAULT '{}',
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_usage_ledger_client_time
    ON usage_ledger (client_id, recorded_at DESC);
CREATE TABLE IF NOT EXISTS invoices (
    id TEXT PRIMARY KEY,
    invoice_number TEXT NOT NULL UNIQUE,
    client_id TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    subtotal_inr REAL NOT NULL,
    gst_inr REAL NOT NULL,
    total_inr REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'issued',
    cashfree_order_id TEXT NOT NULL DEFAULT '',
    cashfree_payment_id TEXT NOT NULL DEFAULT '',
    plan_code TEXT NOT NULL DEFAULT '',
    billing_cycle TEXT NOT NULL DEFAULT '',
    upi_utr TEXT NOT NULL DEFAULT '',
    pdf_url TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS billing_alerts (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    alert_type TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS webhook_events (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    event_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS provider_cost_entries (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL DEFAULT '*',
    cost_category TEXT NOT NULL,
    provider_name TEXT NOT NULL DEFAULT '',
    amount_inr REAL NOT NULL,
    cost_source TEXT NOT NULL DEFAULT 'invoice_reconciled',
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    external_reference TEXT NOT NULL DEFAULT '',
    idempotency_key TEXT NOT NULL UNIQUE,
    notes TEXT NOT NULL DEFAULT '',
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_vendor_subscriptions (
    id TEXT PRIMARY KEY,
    vendor_name TEXT NOT NULL,
    service_category TEXT NOT NULL,
    plan_name TEXT NOT NULL DEFAULT '',
    billing_cycle TEXT NOT NULL DEFAULT 'monthly',
    currency TEXT NOT NULL DEFAULT 'INR',
    amount_original REAL NOT NULL DEFAULT 0,
    fx_rate_to_inr REAL NOT NULL DEFAULT 1.0,
    monthly_equivalent_inr REAL NOT NULL DEFAULT 0,
    credit_balance_inr REAL NOT NULL DEFAULT 0,
    low_credit_threshold_inr REAL NOT NULL DEFAULT 0,
    next_renewal_date TEXT NOT NULL DEFAULT '',
    auto_renew INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'active',
    owner_email TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS finance_budgets (
    id TEXT PRIMARY KEY,
    budget_month TEXT NOT NULL,
    cost_category TEXT NOT NULL,
    budget_inr REAL NOT NULL,
    warn_threshold_pct INTEGER NOT NULL DEFAULT 80,
    notes TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    UNIQUE (budget_month, cost_category)
);
"""


def _money(value: float | Decimal) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    dt = datetime.fromisoformat(str(value))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _period_days(billing_cycle: BillingCycle) -> int:
    return 365 if billing_cycle == "annual" else 30


def _indian_fy_label(dt: datetime) -> str:
    year = dt.year if dt.month >= 4 else dt.year - 1
    return f"{year}-{(year + 1) % 100:02d}"


@dataclass
class SubscriptionRecord:
    client_id: str
    plan_code: PlanCode = "growth"
    billing_cycle: BillingCycle = "monthly"
    status: SubscriptionStatus = "trialing"
    included_voice_minutes: int = 1500
    included_notifications: int = 1000
    overage_policy: OveragePolicy = "auto_overage"
    cashfree_customer_id: str = ""
    cashfree_order_id: str = ""
    gstin: str = ""
    billing_email: str = ""
    current_period_start: datetime = field(default_factory=lambda: datetime.now(UTC))
    current_period_end: datetime = field(
        default_factory=lambda: datetime.now(UTC) + timedelta(days=30)
    )
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class UsageEventRecord:
    id: int
    client_id: str
    metric_type: MetricType
    quantity: float
    unit_rate_inr: float
    amount_inr: float
    idempotency_key: str
    metadata: dict[str, Any] = field(default_factory=dict)
    recorded_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class InvoiceRecord:
    id: str
    invoice_number: str
    client_id: str
    period_start: str
    period_end: str
    subtotal_inr: float
    gst_inr: float
    total_inr: float
    status: Literal["draft", "issued", "paid", "void"] = "issued"
    cashfree_order_id: str = ""
    cashfree_payment_id: str = ""
    plan_code: str = ""
    billing_cycle: str = ""
    upi_utr: str = ""
    pdf_url: str = ""
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class ProviderCostEntry:
    id: str
    client_id: str
    cost_category: CostCategory
    provider_name: str
    amount_inr: float
    cost_source: CostSource
    period_start: str
    period_end: str
    external_reference: str = ""
    idempotency_key: str = ""
    notes: str = ""
    recorded_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class ApiSubscriptionRecord:
    id: str
    vendor_name: str
    service_category: str
    plan_name: str = ""
    billing_cycle: ApiBillingCycle = "monthly"
    currency: CurrencyCode = "INR"
    amount_original: float = 0.0
    fx_rate_to_inr: float = 1.0
    monthly_equivalent_inr: float = 0.0
    credit_balance_inr: float = 0.0
    low_credit_threshold_inr: float = 0.0
    next_renewal_date: str = ""
    auto_renew: bool = True
    status: ApiSubscriptionStatus = "active"
    owner_email: str = ""
    notes: str = ""
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class FinanceBudgetRecord:
    id: str
    budget_month: str
    cost_category: str
    budget_inr: float
    warn_threshold_pct: int = 80
    notes: str = ""
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class BillingStorage:
    """Persists tenant subscriptions, usage ledger events, and GST invoices."""

    def __init__(self, database_url: str = "", sqlite_path: str = "") -> None:
        self._database_url = database_url.strip()
        self._sqlite_path = "" if self._database_url else sqlite_path.strip()
        self._subs: dict[str, SubscriptionRecord] = {}
        self._events: list[UsageEventRecord] = []
        self._invoices: list[InvoiceRecord] = []
        self._seen_keys: set[str] = set()
        self._alerts: dict[str, tuple[str, str, str]] = {}
        self._seen_alert_keys: set[str] = set()
        self._costs: list[ProviderCostEntry] = []
        self._seen_cost_keys: set[str] = set()
        self._api_subs: dict[str, ApiSubscriptionRecord] = {}
        self._budgets: dict[str, FinanceBudgetRecord] = {}
        self._next_id = 1

    @property
    def is_postgres_enabled(self) -> bool:
        return bool(self._database_url)

    @property
    def is_sqlite_enabled(self) -> bool:
        return bool(self._sqlite_path)

    def _sqlite_conn(self) -> sqlite3.Connection:
        db_file = Path(self._sqlite_path)
        db_file.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_file), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.executescript(_SQLITE_BILLING_DDL)
        if not any(row["name"] == "dispatch_state" for row in conn.execute("PRAGMA table_info(billing_alerts)")):
            conn.execute("ALTER TABLE billing_alerts ADD COLUMN dispatch_state TEXT NOT NULL DEFAULT 'sent'")
        sub_cols = {row["name"] for row in conn.execute("PRAGMA table_info(tenant_subscriptions)").fetchall()}
        for col in ("cashfree_customer_id", "cashfree_order_id"):
            if col not in sub_cols:
                conn.execute(f"ALTER TABLE tenant_subscriptions ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(invoices)").fetchall()}
        for col in ("plan_code", "billing_cycle", "upi_utr", "cashfree_order_id", "cashfree_payment_id"):
            if col not in cols:
                conn.execute(f"ALTER TABLE invoices ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
        return conn

    @staticmethod
    def _row_to_sub(r: Any) -> SubscriptionRecord:
        keys = set(r.keys()) if hasattr(r, "keys") else set()
        return SubscriptionRecord(
            client_id=r["client_id"],
            plan_code=r["plan_code"],
            billing_cycle=r["billing_cycle"],
            status=r["status"],
            included_voice_minutes=int(r["included_voice_minutes"]),
            included_notifications=int(r["included_notifications"]),
            overage_policy=r["overage_policy"],
            cashfree_customer_id=(r["cashfree_customer_id"] or "") if "cashfree_customer_id" in keys else "",
            cashfree_order_id=(r["cashfree_order_id"] or "") if "cashfree_order_id" in keys else "",
            gstin=r["gstin"] or "",
            billing_email=r["billing_email"] or "",
            current_period_start=_parse_dt(r["current_period_start"]),
            current_period_end=_parse_dt(r["current_period_end"]),
            updated_at=_parse_dt(r["updated_at"]),
        )

    @staticmethod
    def _row_to_event(r: Any, *, is_sqlite: bool = False) -> UsageEventRecord:
        meta = json.loads(r["metadata"] or "{}") if is_sqlite else (r["metadata"] or {})
        return UsageEventRecord(
            id=int(r["id"]),
            client_id=r["client_id"],
            metric_type=r["metric_type"],
            quantity=float(r["quantity"]),
            unit_rate_inr=float(r["unit_rate_inr"]),
            amount_inr=float(r["amount_inr"]),
            idempotency_key=r["idempotency_key"],
            metadata=meta,
            recorded_at=_parse_dt(r["recorded_at"]),
        )

    def get_or_create_subscription(
        self,
        client_id: str,
        *,
        default_plan: PlanCode = "growth",
        billing_email: str = "",
    ) -> SubscriptionRecord:
        plan = PLAN_CATALOG[default_plan]
        now = datetime.now(UTC)
        period_end = now + timedelta(days=30)

        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url,
                row_factory=dict_row,
                tenant_id=client_id,
            ) as conn:
                q = conn.execute(
                    "SELECT * FROM tenant_subscriptions WHERE client_id = %s",
                    (client_id,),
                )
            r = q.fetchone()
            if r:
                return self._row_to_sub(r)
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id=client_id,
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO tenant_subscriptions (
                        client_id, plan_code, billing_cycle, status,
                        included_voice_minutes, included_notifications, billing_email,
                        current_period_start, current_period_end
                    ) VALUES (%s, %s, 'monthly', 'trialing', %s, %s, %s, %s, %s)
                    ON CONFLICT (client_id) DO NOTHING
                    """,
                    (
                        client_id,
                        default_plan,
                        plan["included_voice_minutes"],
                        plan["included_notifications"],
                        billing_email,
                        now,
                        period_end,
                    ),
                )
                conn.commit()
                cur.execute(
                    "SELECT * FROM tenant_subscriptions WHERE client_id = %s",
                    (client_id,),
                )
                return self._row_to_sub(cur.fetchone())

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute(
                    "SELECT * FROM tenant_subscriptions WHERE client_id = ?",
                    (client_id,),
                ).fetchone()
                if r:
                    return self._row_to_sub(r)
                conn.execute(
                    """
                    INSERT OR IGNORE INTO tenant_subscriptions (
                        client_id, plan_code, billing_cycle, status,
                        included_voice_minutes, included_notifications, billing_email,
                        current_period_start, current_period_end, updated_at
                    ) VALUES (?, ?, 'monthly', 'trialing', ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        client_id,
                        default_plan,
                        plan["included_voice_minutes"],
                        plan["included_notifications"],
                        billing_email,
                        now.isoformat(),
                        period_end.isoformat(),
                        now.isoformat(),
                    ),
                )
                conn.commit()
                r = conn.execute(
                    "SELECT * FROM tenant_subscriptions WHERE client_id = ?",
                    (client_id,),
                ).fetchone()
                return self._row_to_sub(r)

        if client_id not in self._subs:
            self._subs[client_id] = SubscriptionRecord(
                client_id=client_id,
                plan_code=default_plan,
                included_voice_minutes=plan["included_voice_minutes"],
                included_notifications=plan["included_notifications"],
                billing_email=billing_email,
                current_period_start=now,
                current_period_end=period_end,
                updated_at=now,
            )
        return self._subs[client_id]

    def update_subscription(
        self,
        client_id: str,
        *,
        plan_code: PlanCode | None = None,
        billing_cycle: BillingCycle | None = None,
        status: SubscriptionStatus | None = None,
        overage_policy: OveragePolicy | None = None,
        gstin: str | None = None,
        billing_email: str | None = None,
    ) -> SubscriptionRecord:
        sub = self.get_or_create_subscription(client_id)
        next_plan = plan_code or sub.plan_code
        spec = PLAN_CATALOG[next_plan]
        next_cycle = billing_cycle or sub.billing_cycle
        next_status = status or sub.status
        next_policy = overage_policy or sub.overage_policy
        next_gstin = gstin.strip().upper() if gstin is not None else sub.gstin
        next_email = billing_email.strip().lower() if billing_email is not None else sub.billing_email
        inc_mins = spec["included_voice_minutes"] if plan_code else sub.included_voice_minutes
        inc_notifs = spec["included_notifications"] if plan_code else sub.included_notifications
        next_period_end = (
            sub.current_period_start + timedelta(days=_period_days(next_cycle))
            if billing_cycle and billing_cycle != sub.billing_cycle
            else sub.current_period_end
        )
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id=client_id,
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE tenant_subscriptions
                    SET plan_code = %s, billing_cycle = %s, status = %s,
                        included_voice_minutes = %s, included_notifications = %s,
                        overage_policy = %s, gstin = %s, billing_email = %s,
                        current_period_end = %s, updated_at = %s
                    WHERE client_id = %s
                    RETURNING *
                    """,
                    (
                        next_plan,
                        next_cycle,
                        next_status,
                        inc_mins,
                        inc_notifs,
                        next_policy,
                        next_gstin,
                        next_email,
                        next_period_end,
                        now,
                        client_id,
                    ),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_sub(r)

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    UPDATE tenant_subscriptions
                    SET plan_code = ?, billing_cycle = ?, status = ?,
                        included_voice_minutes = ?, included_notifications = ?,
                        overage_policy = ?, gstin = ?, billing_email = ?,
                        current_period_end = ?, updated_at = ?
                    WHERE client_id = ?
                    """,
                    (
                        next_plan,
                        next_cycle,
                        next_status,
                        inc_mins,
                        inc_notifs,
                        next_policy,
                        next_gstin,
                        next_email,
                        next_period_end.isoformat(),
                        now.isoformat(),
                        client_id,
                    ),
                )
                conn.commit()
                r = conn.execute(
                    "SELECT * FROM tenant_subscriptions WHERE client_id = ?", (client_id,)
                ).fetchone()
                return self._row_to_sub(r)

        sub.plan_code = next_plan
        sub.billing_cycle = next_cycle
        sub.status = next_status
        sub.included_voice_minutes = inc_mins
        sub.included_notifications = inc_notifs
        sub.overage_policy = next_policy
        sub.gstin = next_gstin
        sub.billing_email = next_email
        sub.current_period_end = next_period_end
        sub.updated_at = now
        return sub

    def list_usage_events(self, client_id: str, limit: int = 50) -> list[UsageEventRecord]:
        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url,
                row_factory=dict_row,
                tenant_id=client_id,
            ) as conn:
                q = conn.execute(
                    "SELECT * FROM usage_ledger WHERE client_id = %s ORDER BY id DESC LIMIT %s",
                    (client_id, limit),
                )
            return [self._row_to_event(r) for r in q.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM usage_ledger WHERE client_id = ? ORDER BY id DESC LIMIT ?",
                    (client_id, limit),
                ).fetchall()
                return [self._row_to_event(r, is_sqlite=True) for r in rows]
        matching = [e for e in self._events if e.client_id == client_id]
        return list(reversed(matching[-limit:]))

    def _period_totals(
        self, client_id: str, period_start: datetime, period_end: datetime
    ) -> tuple[float, float, float, float]:
        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url,
                row_factory=dict_row,
                tenant_id=client_id,
            ) as conn:
                q = conn.execute(
                    """
                    SELECT
                        COALESCE(SUM(CASE WHEN metric_type = 'voice_minute' THEN quantity ELSE 0 END), 0) AS voice_mins,
                        COALESCE(SUM(CASE WHEN metric_type = 'whatsapp_msg' THEN quantity ELSE 0 END), 0) AS wa_msgs,
                        COALESCE(SUM(CASE WHEN metric_type = 'sms_msg' THEN quantity ELSE 0 END), 0) AS sms_msgs,
                        COALESCE(SUM(amount_inr), 0) AS overage_inr
                    FROM usage_ledger
                    WHERE client_id = %s
                      AND recorded_at >= %s
                      AND recorded_at <= %s
                    """,
                    (client_id, period_start, period_end),
                )
            r = q.fetchone() or {}
            return (
                float(r.get("voice_mins") or 0.0),
                float(r.get("wa_msgs") or 0.0),
                float(r.get("sms_msgs") or 0.0),
                _money(r.get("overage_inr") or 0.0),
            )
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    "SELECT metric_type, quantity, amount_inr, recorded_at FROM usage_ledger WHERE client_id = ?",
                    (client_id,),
                ).fetchall()
                voice_mins = 0.0
                wa_msgs = 0.0
                sms_msgs = 0.0
                overage_dec = Decimal("0.00")
                for r in rows:
                    rec_dt = _parse_dt(r["recorded_at"])
                    if not (period_start <= rec_dt <= period_end):
                        continue
                    mt = r["metric_type"]
                    qty = float(r["quantity"])
                    if mt == "voice_minute":
                        voice_mins += qty
                    elif mt == "whatsapp_msg":
                        wa_msgs += qty
                    elif mt == "sms_msg":
                        sms_msgs += qty
                    overage_dec += Decimal(str(r["amount_inr"]))
                return voice_mins, wa_msgs, sms_msgs, float(overage_dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        events = [
            e
            for e in self._events
            if e.client_id == client_id and period_start <= e.recorded_at <= period_end
        ]
        voice_mins = sum(e.quantity for e in events if e.metric_type == "voice_minute")
        wa_msgs = sum(e.quantity for e in events if e.metric_type == "whatsapp_msg")
        sms_msgs = sum(e.quantity for e in events if e.metric_type == "sms_msg")
        overage_inr = _money(sum(Decimal(str(e.amount_inr)) for e in events))
        return voice_mins, wa_msgs, sms_msgs, overage_inr

    def record_usage_event(
        self,
        *,
        client_id: str,
        metric_type: MetricType,
        quantity: float,
        idempotency_key: str,
        metadata: dict[str, Any] | None = None,
    ) -> UsageEventRecord | None:
        """Record an idempotent usage ledger event; computes overage automatically."""
        if quantity <= 0:
            return None
        sub = self.get_or_create_subscription(client_id)
        spec = PLAN_CATALOG[sub.plan_code]
        used_mins, wa_msgs, sms_msgs, _ = self._period_totals(
            client_id, sub.current_period_start, sub.current_period_end
        )

        unit_rate = 0.0
        billable_overage_qty = 0.0
        if metric_type == "voice_minute":
            unit_rate = float(spec["overage_rate_inr"])
            remaining = max(0.0, float(sub.included_voice_minutes) - used_mins)
            billable_overage_qty = max(0.0, quantity - remaining)
        elif metric_type in ("whatsapp_msg", "sms_msg"):
            unit_rate = float(
                spec["whatsapp_overage_inr"] if metric_type == "whatsapp_msg" else spec["sms_overage_inr"]
            )
            remaining = max(0.0, float(sub.included_notifications) - (wa_msgs + sms_msgs))
            billable_overage_qty = max(0.0, quantity - remaining)

        amount_inr = _money(Decimal(str(billable_overage_qty)) * Decimal(str(unit_rate)))
        now = datetime.now(UTC)
        meta = metadata or {}

        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id=client_id,
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO usage_ledger (
                        client_id, metric_type, quantity, unit_rate_inr, amount_inr, idempotency_key, metadata, recorded_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                    ON CONFLICT (idempotency_key) DO NOTHING
                    RETURNING *
                    """,
                    (
                        client_id,
                        metric_type,
                        quantity,
                        unit_rate if amount_inr > 0 else 0.0,
                        amount_inr,
                        idempotency_key,
                        json.dumps(meta),
                        now,
                    ),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_event(r) if r else None

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO usage_ledger (
                        client_id, metric_type, quantity, unit_rate_inr, amount_inr, idempotency_key, metadata, recorded_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        client_id,
                        metric_type,
                        quantity,
                        unit_rate if amount_inr > 0 else 0.0,
                        amount_inr,
                        idempotency_key,
                        json.dumps(meta),
                        now.isoformat(),
                    ),
                )
                conn.commit()
                if cur.rowcount == 0:
                    return None
                r = conn.execute(
                    "SELECT * FROM usage_ledger WHERE idempotency_key = ?", (idempotency_key,)
                ).fetchone()
                return self._row_to_event(r, is_sqlite=True) if r else None

        if idempotency_key in self._seen_keys:
            return None
        self._seen_keys.add(idempotency_key)
        rec = UsageEventRecord(
            id=self._next_id,
            client_id=client_id,
            metric_type=metric_type,
            quantity=quantity,
            unit_rate_inr=unit_rate if amount_inr > 0 else 0.0,
            amount_inr=amount_inr,
            idempotency_key=idempotency_key,
            metadata=meta,
            recorded_at=now,
        )
        self._next_id += 1
        self._events.append(rec)
        return rec

    def record_call_duration(
        self,
        *,
        client_id: str,
        call_session_id: str,
        duration_seconds: int,
        metadata: dict[str, Any] | None = None,
    ) -> UsageEventRecord | None:
        billable_minutes = max(1, math.ceil(max(1, duration_seconds) / 60))
        meta = {"duration_seconds": duration_seconds, "call_session_id": call_session_id}
        if metadata:
            meta.update(metadata)
        return self.record_usage_event(
            client_id=client_id,
            metric_type="voice_minute",
            quantity=float(billable_minutes),
            idempotency_key=f"voice:{call_session_id}",
            metadata=meta,
        )

    @staticmethod
    def _build_usage_summary_payload(
        client_id: str,
        sub: SubscriptionRecord,
        voice_mins: float,
        wa_msgs: float,
        sms_msgs: float,
        overage_inr: float,
        recent_events: list[UsageEventRecord],
    ) -> dict[str, Any]:
        spec = PLAN_CATALOG[sub.plan_code]
        notifs_used = int(wa_msgs + sms_msgs)
        inc_mins = max(1, sub.included_voice_minutes)
        inc_notifs = max(1, sub.included_notifications)
        minutes_pct = round((voice_mins / inc_mins) * 100, 1)
        notifications_pct = round((notifs_used / inc_notifs) * 100, 1)

        if sub.status in ("paused", "cancelled") or (
            sub.overage_policy == "failover_cap" and voice_mins >= sub.included_voice_minutes
        ):
            quota_alert = "failover_cap_reached"
        elif voice_mins > sub.included_voice_minutes or notifs_used > sub.included_notifications:
            quota_alert = "overage_active"
        elif minutes_pct >= 80 or notifications_pct >= 80:
            quota_alert = "warning_80"
        else:
            quota_alert = "ok"

        base_price = (
            spec["annual_monthly_inr"] if sub.billing_cycle == "annual" else spec["monthly_price_inr"]
        )
        cycle_price = (
            float(spec["annual_monthly_inr"]) * 12
            if sub.billing_cycle == "annual"
            else float(spec["monthly_price_inr"])
        )
        estimated_cogs = round(voice_mins * _ESTIMATED_COGS_PER_MIN_INR, 2)
        total_revenue = round(base_price + overage_inr, 2)

        return {
            "client_id": client_id,
            "subscription": {
                "plan_code": sub.plan_code,
                "plan_name": spec["name"],
                "billing_cycle": sub.billing_cycle,
                "status": sub.status,
                "monthly_price_inr": base_price,
                "cycle_price_inr": cycle_price,
                "overage_rate_inr": spec["overage_rate_inr"],
                "included_voice_minutes": sub.included_voice_minutes,
                "included_notifications": sub.included_notifications,
                "overage_policy": sub.overage_policy,
                "cashfree_order_id": sub.cashfree_order_id,
                "gstin": sub.gstin,
                "billing_email": sub.billing_email,
                "current_period_start": sub.current_period_start.isoformat(),
                "current_period_end": sub.current_period_end.isoformat(),
            },
            "usage": {
                "voice_minutes_used": int(voice_mins),
                "minutes_pct": minutes_pct,
                "overage_minutes": max(0, int(voice_mins) - sub.included_voice_minutes),
                "whatsapp_sent": int(wa_msgs),
                "sms_sent": int(sms_msgs),
                "notifications_used": notifs_used,
                "notifications_pct": notifications_pct,
                "overage_inr": round(overage_inr, 2),
                "estimated_cogs_inr": estimated_cogs,
                "estimated_gross_margin_pct": (
                    round(((total_revenue - estimated_cogs) / total_revenue) * 100, 1)
                    if total_revenue > 0
                    else 0.0
                ),
                "quota_alert": quota_alert,
                "should_failover": quota_alert == "failover_cap_reached",
            },
            "plan_catalog": PLAN_CATALOG,
            "recent_events": [
                {
                    "id": e.id,
                    "metric_type": e.metric_type,
                    "quantity": e.quantity,
                    "unit_rate_inr": e.unit_rate_inr,
                    "amount_inr": e.amount_inr,
                    "recorded_at": e.recorded_at.isoformat(),
                    "metadata": e.metadata,
                }
                for e in recent_events
            ],
        }

    def get_client_usage_summary(
        self, client_id: str, *, billing_email: str = ""
    ) -> dict[str, Any]:
        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url,
                row_factory=dict_row,
                tenant_id=client_id,
            ) as conn:
                q_sub = conn.execute(
                    "SELECT * FROM tenant_subscriptions WHERE client_id = %s",
                    (client_id,),
                )
                q_totals = conn.execute(
                    """
                    SELECT
                        COALESCE(SUM(CASE WHEN ul.metric_type = 'voice_minute' THEN ul.quantity ELSE 0 END), 0) AS voice_mins,
                        COALESCE(SUM(CASE WHEN ul.metric_type = 'whatsapp_msg' THEN ul.quantity ELSE 0 END), 0) AS wa_msgs,
                        COALESCE(SUM(CASE WHEN ul.metric_type = 'sms_msg' THEN ul.quantity ELSE 0 END), 0) AS sms_msgs,
                        COALESCE(SUM(ul.amount_inr), 0) AS overage_inr
                    FROM usage_ledger ul
                    JOIN tenant_subscriptions ts ON ts.client_id = ul.client_id
                    WHERE ul.client_id = %s
                      AND ul.recorded_at >= ts.current_period_start
                      AND ul.recorded_at <= ts.current_period_end
                    """,
                    (client_id,),
                )
                q_events = conn.execute(
                    "SELECT * FROM usage_ledger WHERE client_id = %s ORDER BY id DESC LIMIT 25",
                    (client_id,),
                )
            sub_row = q_sub.fetchone()
            if sub_row is not None:
                sub = self._row_to_sub(sub_row)
                tot = q_totals.fetchone() or {}
                events = [self._row_to_event(r) for r in q_events.fetchall()]
                return self._build_usage_summary_payload(
                    client_id,
                    sub,
                    float(tot.get("voice_mins") or 0.0),
                    float(tot.get("wa_msgs") or 0.0),
                    float(tot.get("sms_msgs") or 0.0),
                    _money(tot.get("overage_inr") or 0.0),
                    events,
                )

        sub = self.get_or_create_subscription(client_id, billing_email=billing_email)
        voice_mins, wa_msgs, sms_msgs, overage_inr = self._period_totals(
            client_id, sub.current_period_start, sub.current_period_end
        )
        return self._build_usage_summary_payload(
            client_id,
            sub,
            voice_mins,
            wa_msgs,
            sms_msgs,
            overage_inr,
            self.list_usage_events(client_id, limit=25),
        )

    def get_admin_usage_summaries(
        self, clients: list[tuple[str, str]]
    ) -> tuple[dict[str, dict[str, Any]], list[InvoiceRecord]]:
        """Load all tenant usage summaries and recent invoices in one pipelined DB trip."""
        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url,
                row_factory=dict_row,
                tenant_id="*",
            ) as conn:
                q_subs = conn.execute("SELECT * FROM tenant_subscriptions")
                q_tots = conn.execute(
                    """
                    SELECT
                        ul.client_id,
                        COALESCE(SUM(CASE WHEN ul.metric_type = 'voice_minute' THEN ul.quantity ELSE 0 END), 0) AS voice_mins,
                        COALESCE(SUM(CASE WHEN ul.metric_type = 'whatsapp_msg' THEN ul.quantity ELSE 0 END), 0) AS wa_msgs,
                        COALESCE(SUM(CASE WHEN ul.metric_type = 'sms_msg' THEN ul.quantity ELSE 0 END), 0) AS sms_msgs,
                        COALESCE(SUM(ul.amount_inr), 0) AS overage_inr
                    FROM usage_ledger ul
                    JOIN tenant_subscriptions ts ON ts.client_id = ul.client_id
                    WHERE ul.recorded_at >= ts.current_period_start
                      AND ul.recorded_at <= ts.current_period_end
                    GROUP BY ul.client_id
                    """
                )
                q_invs = conn.execute("SELECT * FROM invoices ORDER BY created_at DESC LIMIT 30")
            subs_by_cid = {
                r["client_id"]: self._row_to_sub(r) for r in q_subs.fetchall()
            }
            tots_by_cid = {r["client_id"]: r for r in q_tots.fetchall()}
            invoices = [self._row_to_invoice(r) for r in q_invs.fetchall()]
            summaries: dict[str, dict[str, Any]] = {}
            for cid, email in clients:
                sub = subs_by_cid.get(cid)
                if sub is None:
                    summaries[cid] = self.get_client_usage_summary(cid, billing_email=email)
                    continue
                tot = tots_by_cid.get(cid) or {}
                summaries[cid] = self._build_usage_summary_payload(
                    cid,
                    sub,
                    float(tot.get("voice_mins") or 0.0),
                    float(tot.get("wa_msgs") or 0.0),
                    float(tot.get("sms_msgs") or 0.0),
                    _money(tot.get("overage_inr") or 0.0),
                    [],
                )
            return summaries, invoices

        summaries = {}
        for cid, email in clients:
            summaries[cid] = self.get_client_usage_summary(cid, billing_email=email)
        return summaries, self.list_invoices(limit=30)

    def should_failover_inbound(self, client_id: str) -> bool:
        summary = self.get_client_usage_summary(client_id)
        return bool(summary["usage"]["should_failover"])

    @staticmethod
    def _row_to_invoice(r: Any, *, is_sqlite: bool = False) -> InvoiceRecord:
        keys = set(r.keys()) if hasattr(r, "keys") else set()
        cf_pay = (r["cashfree_payment_id"] or "") if "cashfree_payment_id" in keys else ""
        legacy_pay = (r["razorpay_payment_id"] or "") if "razorpay_payment_id" in keys else ""
        return InvoiceRecord(
            id=r["id"] if is_sqlite else str(r["id"]),
            invoice_number=r["invoice_number"],
            client_id=r["client_id"],
            period_start=str(r["period_start"]),
            period_end=str(r["period_end"]),
            subtotal_inr=float(r["subtotal_inr"]),
            gst_inr=float(r["gst_inr"]),
            total_inr=float(r["total_inr"]),
            status=r["status"],
            cashfree_order_id=(r["cashfree_order_id"] or "") if "cashfree_order_id" in keys else "",
            cashfree_payment_id=cf_pay or legacy_pay,
            plan_code=(r["plan_code"] or "") if "plan_code" in keys else "",
            billing_cycle=(r["billing_cycle"] or "") if "billing_cycle" in keys else "",
            upi_utr=(r["upi_utr"] or "") if "upi_utr" in keys else "",
            pdf_url=r["pdf_url"] or "",
            created_at=_parse_dt(r["created_at"]),
        )

    def _next_invoice_number(self, *, offset: int = 0, now: datetime | None = None) -> str:
        ref = now or datetime.now(UTC)
        fy = _indian_fy_label(ref)
        prefix = f"IREC/{fy}/"
        max_seq = 0
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id="*",
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT invoice_number FROM invoices WHERE invoice_number LIKE %s ORDER BY invoice_number DESC LIMIT 1",
                    (f"{prefix}%",),
                )
                row = cur.fetchone()
                if row:
                    try:
                        max_seq = int(str(row["invoice_number"]).rsplit("/", 1)[-1])
                    except ValueError:
                        max_seq = 0
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                row = conn.execute(
                    "SELECT invoice_number FROM invoices WHERE invoice_number LIKE ? ORDER BY invoice_number DESC LIMIT 1",
                    (f"{prefix}%",),
                ).fetchone()
                if row:
                    try:
                        max_seq = int(str(row["invoice_number"]).rsplit("/", 1)[-1])
                    except ValueError:
                        max_seq = 0
        else:
            for inv in self._invoices:
                if inv.invoice_number.startswith(prefix):
                    try:
                        max_seq = max(max_seq, int(inv.invoice_number.rsplit("/", 1)[-1]))
                    except ValueError:
                        continue
        return f"{prefix}{max_seq + 1 + offset:04d}"

    def create_invoice(
        self,
        *,
        client_id: str,
        subtotal_inr: float,
        period_start: str | None = None,
        period_end: str | None = None,
        status: Literal["draft", "issued", "paid", "void"] = "issued",
        cashfree_order_id: str = "",
        cashfree_payment_id: str = "",
        plan_code: str = "",
        billing_cycle: str = "",
        upi_utr: str = "",
        gst_rate: float = 0.18,
    ) -> InvoiceRecord:
        sub = self.get_or_create_subscription(client_id)
        p_start = period_start or sub.current_period_start.date().isoformat()
        p_end = period_end or sub.current_period_end.date().isoformat()
        subtotal_dec = Decimal(str(max(0.0, float(subtotal_inr)))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        gst_dec = (subtotal_dec * Decimal(str(max(0.0, float(gst_rate))))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        total_dec = (subtotal_dec + gst_dec).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        subtotal = float(subtotal_dec)
        gst = float(gst_dec)
        total = float(total_dec)
        inv_id = str(uuid4())
        now = datetime.now(UTC)
        pdf_url = f"/api/v1/invoices/{inv_id}/receipt"

        if self.is_postgres_enabled:
            for attempt in range(5):
                inv_num = self._next_invoice_number(offset=attempt, now=now)
                try:
                    with (
                        pg_connection(
                            self._database_url,
                            row_factory=dict_row,
                            tenant_id=client_id,
                        ) as conn,
                        conn.cursor() as cur,
                    ):
                        cur.execute(
                            """
                            INSERT INTO invoices (
                                id, invoice_number, client_id, period_start, period_end,
                                subtotal_inr, gst_inr, total_inr, status, cashfree_order_id, cashfree_payment_id,
                                plan_code, billing_cycle, upi_utr, pdf_url, created_at
                            ) VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            RETURNING *
                            """,
                            (inv_id, inv_num, client_id, p_start, p_end, subtotal, gst, total, status, cashfree_order_id, cashfree_payment_id, plan_code, billing_cycle, upi_utr, pdf_url, now),
                        )
                        r = cur.fetchone()
                        conn.commit()
                        return self._row_to_invoice(r)
                except psycopg.errors.UniqueViolation:
                    if attempt == 4:
                        raise

        if self.is_sqlite_enabled:
            for attempt in range(5):
                inv_num = self._next_invoice_number(offset=attempt, now=now)
                try:
                    with self._sqlite_conn() as conn:
                        conn.execute(
                            """
                            INSERT INTO invoices (
                                id, invoice_number, client_id, period_start, period_end,
                                subtotal_inr, gst_inr, total_inr, status, cashfree_order_id, cashfree_payment_id,
                                plan_code, billing_cycle, upi_utr, pdf_url, created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (inv_id, inv_num, client_id, p_start, p_end, subtotal, gst, total, status, cashfree_order_id, cashfree_payment_id, plan_code, billing_cycle, upi_utr, pdf_url, now.isoformat()),
                        )
                        conn.commit()
                        r = conn.execute("SELECT * FROM invoices WHERE id = ?", (inv_id,)).fetchone()
                        return self._row_to_invoice(r, is_sqlite=True)
                except sqlite3.IntegrityError:
                    if attempt == 4:
                        raise

        inv_num = self._next_invoice_number(now=now)
        rec = InvoiceRecord(
            id=inv_id,
            invoice_number=inv_num,
            client_id=client_id,
            period_start=p_start,
            period_end=p_end,
            subtotal_inr=subtotal,
            gst_inr=gst,
            total_inr=total,
            status=status,
            cashfree_order_id=cashfree_order_id,
            cashfree_payment_id=cashfree_payment_id,
            plan_code=plan_code,
            billing_cycle=billing_cycle,
            upi_utr=upi_utr,
            pdf_url=pdf_url,
            created_at=now,
        )
        self._invoices.append(rec)
        return rec

    def list_invoices(self, client_id: str | None = None, limit: int = 50) -> list[InvoiceRecord]:
        if self.is_postgres_enabled:
            with pg_pipeline(
                self._database_url,
                row_factory=dict_row,
                tenant_id=client_id or "*",
            ) as conn:
                if client_id:
                    q = conn.execute(
                        "SELECT * FROM invoices WHERE client_id = %s ORDER BY created_at DESC LIMIT %s",
                        (client_id, limit),
                    )
                else:
                    q = conn.execute("SELECT * FROM invoices ORDER BY created_at DESC LIMIT %s", (limit,))
            return [self._row_to_invoice(r) for r in q.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                if client_id:
                    rows = conn.execute(
                        "SELECT * FROM invoices WHERE client_id = ? ORDER BY created_at DESC LIMIT ?",
                        (client_id, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM invoices ORDER BY created_at DESC LIMIT ?", (limit,)
                    ).fetchall()
                return [self._row_to_invoice(r, is_sqlite=True) for r in rows]
        items = [i for i in self._invoices if not client_id or i.client_id == client_id]
        return list(reversed(items[-limit:]))

    def get_invoice(self, invoice_id: str) -> InvoiceRecord | None:
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id="*",
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute("SELECT * FROM invoices WHERE id = %s::uuid", (invoice_id,))
                r = cur.fetchone()
                return self._row_to_invoice(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
                return self._row_to_invoice(r, is_sqlite=True) if r else None
        return next((i for i in self._invoices if i.id == invoice_id), None)

    def set_invoice_upi_utr(self, invoice_id: str, upi_utr: str) -> InvoiceRecord | None:
        clean_utr = upi_utr.strip().upper()
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id="*",
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE invoices
                    SET upi_utr = %s
                    WHERE id = %s::uuid AND status <> 'paid'
                    RETURNING *
                    """,
                    (clean_utr, invoice_id),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_invoice(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    "UPDATE invoices SET upi_utr = ? WHERE id = ? AND status <> 'paid'",
                    (clean_utr, invoice_id),
                )
                conn.commit()
                r = conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
                return self._row_to_invoice(r, is_sqlite=True) if r else None
        inv = self.get_invoice(invoice_id)
        if inv and inv.status != "paid":
            inv.upi_utr = clean_utr
        return inv

    def mark_invoice_paid(
        self, invoice_id: str, cashfree_payment_id: str = ""
    ) -> InvoiceRecord | None:
        existing = self.get_invoice(invoice_id)
        effective_ref = cashfree_payment_id.strip() or (
            f"upi_utr:{existing.upi_utr}" if existing and existing.upi_utr else ""
        )
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id="*",
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE invoices
                    SET status = 'paid',
                        cashfree_payment_id = CASE WHEN %s <> '' THEN %s ELSE cashfree_payment_id END
                    WHERE id = %s::uuid
                    RETURNING *
                    """,
                    (effective_ref, effective_ref, invoice_id),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_invoice(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    UPDATE invoices
                    SET status = 'paid',
                        cashfree_payment_id = CASE WHEN ? <> '' THEN ? ELSE cashfree_payment_id END
                    WHERE id = ?
                    """,
                    (effective_ref, effective_ref, invoice_id),
                )
                conn.commit()
                r = conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
                return self._row_to_invoice(r, is_sqlite=True) if r else None
        inv = self.get_invoice(invoice_id)
        if inv:
            inv.status = "paid"
            if effective_ref:
                inv.cashfree_payment_id = effective_ref
        return inv

    def get_invoice_by_cashfree_order_id(self, order_id: str) -> InvoiceRecord | None:
        if not order_id:
            return None
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id="*",
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM invoices WHERE cashfree_order_id = %s ORDER BY created_at DESC LIMIT 1",
                    (order_id,),
                )
                r = cur.fetchone()
                return self._row_to_invoice(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute(
                    "SELECT * FROM invoices WHERE cashfree_order_id = ? ORDER BY created_at DESC LIMIT 1",
                    (order_id,),
                ).fetchone()
                return self._row_to_invoice(r, is_sqlite=True) if r else None
        return next(
            (i for i in reversed(self._invoices) if i.cashfree_order_id == order_id),
            None,
        )

    def attach_cashfree_order(
        self,
        *,
        client_id: str,
        customer_id: str,
        order_id: str,
        status: SubscriptionStatus = "active",
    ) -> SubscriptionRecord:
        self.get_or_create_subscription(client_id)
        now = datetime.now(UTC)
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id=client_id,
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE tenant_subscriptions
                    SET cashfree_customer_id = %s, cashfree_order_id = %s, status = %s, updated_at = %s
                    WHERE client_id = %s
                    RETURNING *
                    """,
                    (customer_id, order_id, status, now, client_id),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_sub(r)
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    UPDATE tenant_subscriptions
                    SET cashfree_customer_id = ?, cashfree_order_id = ?, status = ?, updated_at = ?
                    WHERE client_id = ?
                    """,
                    (customer_id, order_id, status, now.isoformat(), client_id),
                )
                conn.commit()
                r = conn.execute(
                    "SELECT * FROM tenant_subscriptions WHERE client_id = ?", (client_id,)
                ).fetchone()
                return self._row_to_sub(r)
        sub = self._subs[client_id]
        sub.cashfree_customer_id = customer_id
        sub.cashfree_order_id = order_id
        sub.status = status
        sub.updated_at = now
        return sub

    def get_by_cashfree_order_id(self, order_id: str) -> SubscriptionRecord | None:
        if not order_id:
            return None
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id="*",
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM tenant_subscriptions WHERE cashfree_order_id = %s",
                    (order_id,),
                )
                r = cur.fetchone()
                return self._row_to_sub(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute(
                    "SELECT * FROM tenant_subscriptions WHERE cashfree_order_id = ?",
                    (order_id,),
                ).fetchone()
                return self._row_to_sub(r) if r else None
        return next(
            (s for s in self._subs.values() if s.cashfree_order_id == order_id),
            None,
        )

    def reserve_billing_alert(
        self, *, idempotency_key: str, client_id: str, alert_type: str, detail: str,
    ) -> str | None:
        """Only a confirmed rejection can be retried. Each attempt has a fresh token."""
        token = str(uuid4())
        now = datetime.now(UTC)
        sql = """
            INSERT INTO billing_alerts
                (id, client_id, alert_type, idempotency_key, detail, created_at, dispatch_state)
            VALUES (%s, %s, %s, %s, %s, %s, 'pending')
            ON CONFLICT (idempotency_key) DO UPDATE SET
                id = excluded.id, dispatch_state = 'pending', detail = excluded.detail,
                created_at = excluded.created_at
            WHERE billing_alerts.dispatch_state = 'rejected' AND billing_alerts.client_id = excluded.client_id
        """
        args = (token, client_id, alert_type, idempotency_key, detail)
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=client_id) as conn, conn.cursor() as cur:
                cur.execute(sql, (*args, now))
                conn.commit()
                return token if cur.rowcount else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute(sql.replace("%s", "?"), (*args, now.isoformat()))
                return token if cur.rowcount else None
        prior = self._alerts.get(idempotency_key)
        if prior and (prior[0] != client_id or prior[2] != "rejected"):
            return None
        self._alerts[idempotency_key] = (client_id, token, "pending")
        return token

    def reconcile_billing_alert(
        self, client_id: str, idempotency_key: str, token: str,
        state: Literal["sent", "rejected", "unknown"],
    ) -> bool:
        """Resolve a reservation from provider evidence, ignoring stale attempt tokens."""
        sql = """
            UPDATE billing_alerts SET dispatch_state = %s
            WHERE client_id = %s AND idempotency_key = %s AND id = %s
              AND dispatch_state IN ('pending', 'unknown')
        """
        args = (state, client_id, idempotency_key, token)
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=client_id) as conn, conn.cursor() as cur:
                cur.execute(sql, args)
                conn.commit()
                return cur.rowcount == 1
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                return conn.execute(sql.replace("%s", "?"), args).rowcount == 1
        prior = self._alerts.get(idempotency_key)
        if not prior or prior[:2] != (client_id, token) or prior[2] not in ("pending", "unknown"):
            return False
        self._alerts[idempotency_key] = (client_id, token, state)
        return True

    def record_webhook_event_once(
        self,
        *,
        provider: str,
        idempotency_key: str,
        event_name: str = "",
    ) -> bool:
        """Record an idempotent external webhook event; returns True only on first delivery."""
        now = datetime.now(UTC)
        ev_id = str(uuid4())
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id="*") as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO webhook_events (id, provider, idempotency_key, event_name, created_at)
                    VALUES (%s::uuid, %s, %s, %s, %s)
                    ON CONFLICT (idempotency_key) DO NOTHING
                    RETURNING id
                    """,
                    (ev_id, provider, idempotency_key, event_name, now),
                )
                inserted = cur.fetchone() is not None
                conn.commit()
                return inserted
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO webhook_events (id, provider, idempotency_key, event_name, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (ev_id, provider, idempotency_key, event_name, now.isoformat()),
                )
                conn.commit()
                return cur.rowcount > 0
        mem_key = f"wh:{idempotency_key}"
        if mem_key in self._seen_alert_keys:
            return False
        self._seen_alert_keys.add(mem_key)
        return True

    @staticmethod
    def _row_to_cost(r: Any) -> ProviderCostEntry:
        return ProviderCostEntry(
            id=str(r["id"]),
            client_id=r["client_id"],
            cost_category=r["cost_category"],
            provider_name=r["provider_name"] or "",
            amount_inr=float(r["amount_inr"] or 0.0),
            cost_source=r["cost_source"],
            period_start=str(r["period_start"]),
            period_end=str(r["period_end"]),
            external_reference=r["external_reference"] or "",
            idempotency_key=r["idempotency_key"],
            notes=r["notes"] or "",
            recorded_at=_parse_dt(r["recorded_at"]),
        )

    def record_provider_cost(
        self,
        *,
        client_id: str = "*",
        cost_category: CostCategory,
        provider_name: str,
        amount_inr: float,
        cost_source: CostSource = "invoice_reconciled",
        period_start: str,
        period_end: str,
        external_reference: str = "",
        idempotency_key: str = "",
        notes: str = "",
    ) -> tuple[ProviderCostEntry, bool]:
        """Record an invoiced or rate-card vendor cost item idempotently."""
        cid = client_id.strip() or "*"
        clean_amt = _money(max(0.0, float(amount_inr)))
        eff_key = idempotency_key.strip() or f"cost:{cid}:{cost_category}:{provider_name}:{period_start}:{period_end}:{external_reference or uuid4().hex[:8]}"
        cost_id = str(uuid4())
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=cid) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO provider_cost_entries (
                        id, client_id, cost_category, provider_name, amount_inr, cost_source,
                        period_start, period_end, external_reference, idempotency_key, notes, recorded_at
                    ) VALUES (%s::uuid, %s, %s, %s, %s, %s, %s::date, %s::date, %s, %s, %s, %s)
                    ON CONFLICT (idempotency_key) DO NOTHING
                    RETURNING *
                    """,
                    (
                        cost_id,
                        cid,
                        cost_category,
                        provider_name.strip(),
                        clean_amt,
                        cost_source,
                        period_start,
                        period_end,
                        external_reference.strip(),
                        eff_key,
                        notes.strip(),
                        now,
                    ),
                )
                r = cur.fetchone()
                created = r is not None
                if not r:
                    cur.execute("SELECT * FROM provider_cost_entries WHERE idempotency_key = %s", (eff_key,))
                    r = cur.fetchone()
                conn.commit()
                return self._row_to_cost(r), created

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                existing = conn.execute(
                    "SELECT * FROM provider_cost_entries WHERE idempotency_key = ?", (eff_key,)
                ).fetchone()
                if existing:
                    return self._row_to_cost(existing), False
                conn.execute(
                    """
                    INSERT INTO provider_cost_entries (
                        id, client_id, cost_category, provider_name, amount_inr, cost_source,
                        period_start, period_end, external_reference, idempotency_key, notes, recorded_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        cost_id,
                        cid,
                        cost_category,
                        provider_name.strip(),
                        clean_amt,
                        cost_source,
                        period_start,
                        period_end,
                        external_reference.strip(),
                        eff_key,
                        notes.strip(),
                        now.isoformat(),
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM provider_cost_entries WHERE id = ?", (cost_id,)).fetchone()
                return self._row_to_cost(row), True

        for rec in self._costs:
            if rec.idempotency_key == eff_key:
                return rec, False
        rec = ProviderCostEntry(
            id=cost_id,
            client_id=cid,
            cost_category=cost_category,
            provider_name=provider_name.strip(),
            amount_inr=clean_amt,
            cost_source=cost_source,
            period_start=period_start,
            period_end=period_end,
            external_reference=external_reference.strip(),
            idempotency_key=eff_key,
            notes=notes.strip(),
            recorded_at=now,
        )
        self._costs.append(rec)
        return rec, True

    def list_provider_costs(
        self, *, client_id: str | None = None, limit: int = 200
    ) -> list[ProviderCostEntry]:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id or "*") as conn,
                conn.cursor() as cur,
            ):
                if client_id:
                    cur.execute(
                        "SELECT * FROM provider_cost_entries WHERE client_id = %s ORDER BY recorded_at DESC LIMIT %s",
                        (client_id, limit),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM provider_cost_entries ORDER BY recorded_at DESC LIMIT %s",
                        (limit,),
                    )
                return [self._row_to_cost(r) for r in cur.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                if client_id:
                    rows = conn.execute(
                        "SELECT * FROM provider_cost_entries WHERE client_id = ? ORDER BY recorded_at DESC LIMIT ?",
                        (client_id, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM provider_cost_entries ORDER BY recorded_at DESC LIMIT ?",
                        (limit,),
                    ).fetchall()
                return [self._row_to_cost(r) for r in rows]
        items = [c for c in self._costs if not client_id or c.client_id == client_id]
        return list(reversed(items[-limit:]))

    def delete_provider_cost(self, cost_id: str) -> bool:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id="*") as conn,
                conn.cursor() as cur,
            ):
                cur.execute("DELETE FROM provider_cost_entries WHERE id = %s::uuid", (cost_id,))
                deleted = cur.rowcount > 0
                conn.commit()
                return deleted
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute("DELETE FROM provider_cost_entries WHERE id = ?", (cost_id,))
                conn.commit()
                return cur.rowcount > 0
        before = len(self._costs)
        self._costs = [c for c in self._costs if c.id != cost_id]
        return len(self._costs) < before

    @staticmethod
    def _row_to_api_sub(r: Any) -> ApiSubscriptionRecord:
        return ApiSubscriptionRecord(
            id=str(r["id"]),
            vendor_name=r["vendor_name"],
            service_category=r["service_category"],
            plan_name=r["plan_name"] or "",
            billing_cycle=r["billing_cycle"],
            currency=r["currency"],
            amount_original=float(r["amount_original"]),
            fx_rate_to_inr=float(r["fx_rate_to_inr"]),
            monthly_equivalent_inr=float(r["monthly_equivalent_inr"]),
            credit_balance_inr=float(r["credit_balance_inr"]),
            low_credit_threshold_inr=float(r["low_credit_threshold_inr"]),
            next_renewal_date=r["next_renewal_date"] or "",
            auto_renew=bool(r["auto_renew"]),
            status=r["status"],
            owner_email=r["owner_email"] or "",
            notes=r["notes"] or "",
            updated_at=_parse_dt(r["updated_at"]),
        )

    def upsert_api_subscription(
        self,
        *,
        sub_id: str | None = None,
        vendor_name: str,
        service_category: str,
        plan_name: str = "",
        billing_cycle: ApiBillingCycle = "monthly",
        currency: CurrencyCode = "INR",
        amount_original: float = 0.0,
        fx_rate_to_inr: float = 1.0,
        credit_balance_inr: float = 0.0,
        low_credit_threshold_inr: float = 0.0,
        next_renewal_date: str = "",
        auto_renew: bool = True,
        status: ApiSubscriptionStatus = "active",
        owner_email: str = "",
        notes: str = "",
    ) -> ApiSubscriptionRecord:
        eff_id = (sub_id or "").strip() or str(uuid4())
        eff_fx = 1.0 if currency == "INR" else max(0.01, float(fx_rate_to_inr))
        eff_amt = _money(max(0.0, float(amount_original)))
        inr_total = eff_amt * eff_fx
        monthly_eq = _money(inr_total / 12.0) if billing_cycle == "annual" else _money(inr_total)
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id="*") as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO api_vendor_subscriptions (
                        id, vendor_name, service_category, plan_name, billing_cycle, currency,
                        amount_original, fx_rate_to_inr, monthly_equivalent_inr, credit_balance_inr,
                        low_credit_threshold_inr, next_renewal_date, auto_renew, status,
                        owner_email, notes, updated_at
                    ) VALUES (
                        %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        vendor_name = EXCLUDED.vendor_name,
                        service_category = EXCLUDED.service_category,
                        plan_name = EXCLUDED.plan_name,
                        billing_cycle = EXCLUDED.billing_cycle,
                        currency = EXCLUDED.currency,
                        amount_original = EXCLUDED.amount_original,
                        fx_rate_to_inr = EXCLUDED.fx_rate_to_inr,
                        monthly_equivalent_inr = EXCLUDED.monthly_equivalent_inr,
                        credit_balance_inr = EXCLUDED.credit_balance_inr,
                        low_credit_threshold_inr = EXCLUDED.low_credit_threshold_inr,
                        next_renewal_date = EXCLUDED.next_renewal_date,
                        auto_renew = EXCLUDED.auto_renew,
                        status = EXCLUDED.status,
                        owner_email = EXCLUDED.owner_email,
                        notes = EXCLUDED.notes,
                        updated_at = EXCLUDED.updated_at
                    RETURNING *
                    """,
                    (
                        eff_id,
                        vendor_name.strip(),
                        service_category.strip(),
                        plan_name.strip(),
                        billing_cycle,
                        currency,
                        eff_amt,
                        round(eff_fx, 4),
                        monthly_eq,
                        _money(max(0.0, float(credit_balance_inr))),
                        _money(max(0.0, float(low_credit_threshold_inr))),
                        next_renewal_date.strip(),
                        bool(auto_renew),
                        status,
                        owner_email.strip().lower(),
                        notes.strip(),
                        now,
                    ),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_api_sub(r)

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO api_vendor_subscriptions (
                        id, vendor_name, service_category, plan_name, billing_cycle, currency,
                        amount_original, fx_rate_to_inr, monthly_equivalent_inr, credit_balance_inr,
                        low_credit_threshold_inr, next_renewal_date, auto_renew, status,
                        owner_email, notes, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (id) DO UPDATE SET
                        vendor_name = excluded.vendor_name,
                        service_category = excluded.service_category,
                        plan_name = excluded.plan_name,
                        billing_cycle = excluded.billing_cycle,
                        currency = excluded.currency,
                        amount_original = excluded.amount_original,
                        fx_rate_to_inr = excluded.fx_rate_to_inr,
                        monthly_equivalent_inr = excluded.monthly_equivalent_inr,
                        credit_balance_inr = excluded.credit_balance_inr,
                        low_credit_threshold_inr = excluded.low_credit_threshold_inr,
                        next_renewal_date = excluded.next_renewal_date,
                        auto_renew = excluded.auto_renew,
                        status = excluded.status,
                        owner_email = excluded.owner_email,
                        notes = excluded.notes,
                        updated_at = excluded.updated_at
                    """,
                    (
                        eff_id,
                        vendor_name.strip(),
                        service_category.strip(),
                        plan_name.strip(),
                        billing_cycle,
                        currency,
                        eff_amt,
                        round(eff_fx, 4),
                        monthly_eq,
                        _money(max(0.0, float(credit_balance_inr))),
                        _money(max(0.0, float(low_credit_threshold_inr))),
                        next_renewal_date.strip(),
                        1 if auto_renew else 0,
                        status,
                        owner_email.strip().lower(),
                        notes.strip(),
                        now.isoformat(),
                    ),
                )
                conn.commit()
                row = conn.execute(
                    "SELECT * FROM api_vendor_subscriptions WHERE id = ?", (eff_id,)
                ).fetchone()
                return self._row_to_api_sub(row)

        rec = ApiSubscriptionRecord(
            id=eff_id,
            vendor_name=vendor_name.strip(),
            service_category=service_category.strip(),
            plan_name=plan_name.strip(),
            billing_cycle=billing_cycle,
            currency=currency,
            amount_original=eff_amt,
            fx_rate_to_inr=round(eff_fx, 4),
            monthly_equivalent_inr=monthly_eq,
            credit_balance_inr=_money(max(0.0, float(credit_balance_inr))),
            low_credit_threshold_inr=_money(max(0.0, float(low_credit_threshold_inr))),
            next_renewal_date=next_renewal_date.strip(),
            auto_renew=bool(auto_renew),
            status=status,
            owner_email=owner_email.strip().lower(),
            notes=notes.strip(),
            updated_at=now,
        )
        self._api_subs[eff_id] = rec
        return rec

    def list_api_subscriptions(
        self, *, status: str | None = None
    ) -> list[ApiSubscriptionRecord]:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id="*") as conn,
                conn.cursor() as cur,
            ):
                if status:
                    cur.execute(
                        "SELECT * FROM api_vendor_subscriptions WHERE status = %s ORDER BY monthly_equivalent_inr DESC, vendor_name ASC",
                        (status,),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM api_vendor_subscriptions ORDER BY monthly_equivalent_inr DESC, vendor_name ASC"
                    )
                return [self._row_to_api_sub(r) for r in cur.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                if status:
                    rows = conn.execute(
                        "SELECT * FROM api_vendor_subscriptions WHERE status = ? ORDER BY monthly_equivalent_inr DESC, vendor_name ASC",
                        (status,),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM api_vendor_subscriptions ORDER BY monthly_equivalent_inr DESC, vendor_name ASC"
                    ).fetchall()
                return [self._row_to_api_sub(r) for r in rows]
        items = [s for s in self._api_subs.values() if not status or s.status == status]
        return sorted(items, key=lambda s: (-s.monthly_equivalent_inr, s.vendor_name))

    def delete_api_subscription(self, sub_id: str) -> bool:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id="*") as conn,
                conn.cursor() as cur,
            ):
                cur.execute("DELETE FROM api_vendor_subscriptions WHERE id = %s::uuid", (sub_id,))
                deleted = cur.rowcount > 0
                conn.commit()
                return deleted
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute("DELETE FROM api_vendor_subscriptions WHERE id = ?", (sub_id,))
                conn.commit()
                return cur.rowcount > 0
        return self._api_subs.pop(sub_id, None) is not None

    @staticmethod
    def _row_to_budget(r: Any) -> FinanceBudgetRecord:
        return FinanceBudgetRecord(
            id=str(r["id"]),
            budget_month=r["budget_month"],
            cost_category=r["cost_category"],
            budget_inr=float(r["budget_inr"]),
            warn_threshold_pct=int(r["warn_threshold_pct"]),
            notes=r["notes"] or "",
            updated_at=_parse_dt(r["updated_at"]),
        )

    def upsert_finance_budget(
        self,
        *,
        budget_month: str,
        cost_category: str,
        budget_inr: float,
        warn_threshold_pct: int = 80,
        notes: str = "",
    ) -> FinanceBudgetRecord:
        month = budget_month.strip()
        cat = cost_category.strip()
        amt = _money(max(0.0, float(budget_inr)))
        warn_pct = max(1, min(100, int(warn_threshold_pct)))
        budget_id = str(uuid4())
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id="*") as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO finance_budgets (
                        id, budget_month, cost_category, budget_inr, warn_threshold_pct, notes, updated_at
                    ) VALUES (%s::uuid, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (budget_month, cost_category) DO UPDATE SET
                        budget_inr = EXCLUDED.budget_inr,
                        warn_threshold_pct = EXCLUDED.warn_threshold_pct,
                        notes = EXCLUDED.notes,
                        updated_at = EXCLUDED.updated_at
                    RETURNING *
                    """,
                    (budget_id, month, cat, amt, warn_pct, notes.strip(), now),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_budget(r)

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO finance_budgets (
                        id, budget_month, cost_category, budget_inr, warn_threshold_pct, notes, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (budget_month, cost_category) DO UPDATE SET
                        budget_inr = excluded.budget_inr,
                        warn_threshold_pct = excluded.warn_threshold_pct,
                        notes = excluded.notes,
                        updated_at = excluded.updated_at
                    """,
                    (budget_id, month, cat, amt, warn_pct, notes.strip(), now.isoformat()),
                )
                conn.commit()
                row = conn.execute(
                    "SELECT * FROM finance_budgets WHERE budget_month = ? AND cost_category = ?",
                    (month, cat),
                ).fetchone()
                return self._row_to_budget(row)

        key = f"{month}:{cat}"
        existing = self._budgets.get(key)
        rec = FinanceBudgetRecord(
            id=existing.id if existing else budget_id,
            budget_month=month,
            cost_category=cat,
            budget_inr=amt,
            warn_threshold_pct=warn_pct,
            notes=notes.strip(),
            updated_at=now,
        )
        self._budgets[key] = rec
        return rec

    def list_finance_budgets(
        self, *, budget_month: str | None = None
    ) -> list[FinanceBudgetRecord]:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id="*") as conn,
                conn.cursor() as cur,
            ):
                if budget_month:
                    cur.execute(
                        "SELECT * FROM finance_budgets WHERE budget_month = %s ORDER BY cost_category ASC",
                        (budget_month,),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM finance_budgets ORDER BY budget_month DESC, cost_category ASC"
                    )
                return [self._row_to_budget(r) for r in cur.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                if budget_month:
                    rows = conn.execute(
                        "SELECT * FROM finance_budgets WHERE budget_month = ? ORDER BY cost_category ASC",
                        (budget_month,),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM finance_budgets ORDER BY budget_month DESC, cost_category ASC"
                    ).fetchall()
                return [self._row_to_budget(r) for r in rows]
        items = [b for b in self._budgets.values() if not budget_month or b.budget_month == budget_month]
        return sorted(items, key=lambda b: (b.budget_month, b.cost_category))

    def delete_finance_budget(self, budget_id: str) -> bool:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id="*") as conn,
                conn.cursor() as cur,
            ):
                cur.execute("DELETE FROM finance_budgets WHERE id = %s::uuid", (budget_id,))
                deleted = cur.rowcount > 0
                conn.commit()
                return deleted
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute("DELETE FROM finance_budgets WHERE id = ?", (budget_id,))
                conn.commit()
                return cur.rowcount > 0
        for k, v in list(self._budgets.items()):
            if v.id == budget_id:
                del self._budgets[k]
                return True
        return False
