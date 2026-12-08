"""Usage metering, tenant subscription plans, and quota enforcement storage."""

from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from threading import Lock
from typing import Any, Literal
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from ireceptionist.integrations.pg_pool import pg_connection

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

PLAN_CATALOG: dict[str, dict[str, Any]] = {
    "pilot": {
        "name": "14-Day Guided Pilot",
        "monthly_price_inr": 999,
        "annual_monthly_inr": 999,
        "included_voice_minutes": 100,
        "included_notifications": 50,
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
    razorpay_customer_id TEXT NOT NULL DEFAULT '',
    razorpay_subscription_id TEXT NOT NULL DEFAULT '',
    gstin TEXT NOT NULL DEFAULT '',
    billing_email TEXT NOT NULL DEFAULT '',
    current_period_start TEXT NOT NULL,
    current_period_end TEXT NOT NULL,
    razorpay_event_created_at INTEGER NOT NULL DEFAULT 0,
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
    razorpay_payment_id TEXT NOT NULL DEFAULT '',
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
    razorpay_customer_id: str = ""
    razorpay_subscription_id: str = ""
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
    razorpay_payment_id: str = ""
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


@dataclass(frozen=True)
class RazorpayCharge:
    payment_id: str
    amount_minor: int
    period_start: str
    period_end: str

    def matches(self, invoice: InvoiceRecord) -> bool:
        return (
            invoice.period_start == self.period_start
            and invoice.period_end == self.period_end
            and Decimal(str(invoice.total_inr)) * 100 == self.amount_minor
        )


class PaymentReconciliationRequired(ValueError):
    """A provider charge cannot safely settle a local invoice."""


class BillingStorage:
    """Persists tenant subscriptions, usage ledger events, and GST invoices."""

    def __init__(self, database_url: str = "", sqlite_path: str = "") -> None:
        self._database_url = database_url.strip()
        self._sqlite_path = "" if self._database_url else sqlite_path.strip()
        self._subs: dict[str, SubscriptionRecord] = {}
        self._events: list[UsageEventRecord] = []
        self._invoices: list[InvoiceRecord] = []
        self._seen_keys: set[str] = set()
        self._alerts: list[dict[str, str]] = []
        self._seen_alert_keys: set[str] = set()
        self._costs: list[ProviderCostEntry] = []
        self._seen_cost_keys: set[str] = set()
        self._razorpay_event_times: dict[str, int] = {}
        self._razorpay_lock = Lock()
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
        return conn

    @staticmethod
    def _row_to_sub(r: Any) -> SubscriptionRecord:
        return SubscriptionRecord(
            client_id=r["client_id"],
            plan_code=r["plan_code"],
            billing_cycle=r["billing_cycle"],
            status=r["status"],
            included_voice_minutes=int(r["included_voice_minutes"]),
            included_notifications=int(r["included_notifications"]),
            overage_policy=r["overage_policy"],
            razorpay_customer_id=r["razorpay_customer_id"] or "",
            razorpay_subscription_id=r["razorpay_subscription_id"] or "",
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
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id=client_id,
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM tenant_subscriptions WHERE client_id = %s",
                    (client_id,),
                )
                r = cur.fetchone()
                if r:
                    return self._row_to_sub(r)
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
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id=client_id,
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM usage_ledger WHERE client_id = %s ORDER BY id DESC LIMIT %s",
                    (client_id, limit),
                )
                return [self._row_to_event(r) for r in cur.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM usage_ledger WHERE client_id = ? ORDER BY id DESC LIMIT ?",
                    (client_id, limit),
                ).fetchall()
                return [self._row_to_event(r, is_sqlite=True) for r in rows]
        matching = [e for e in self._events if e.client_id == client_id]
        return list(reversed(matching[-limit:]))

    @staticmethod
    def _postgres_period_totals(
        cur: psycopg.Cursor, client_id: str, period_start: datetime, period_end: datetime
    ) -> tuple[Decimal, Decimal, Decimal, Decimal]:
        cur.execute(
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
        r = cur.fetchone() or {}
        return (
            r.get("voice_mins") or Decimal(0),
            r.get("wa_msgs") or Decimal(0),
            r.get("sms_msgs") or Decimal(0),
            r.get("overage_inr") or Decimal(0),
        )

    def _period_totals(
        self, client_id: str, period_start: datetime, period_end: datetime
    ) -> tuple[float, float, float, float]:
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id=client_id,
                ) as conn,
                conn.cursor() as cur,
            ):
                voice, whatsapp, sms, overage = self._postgres_period_totals(cur, client_id, period_start, period_end)
                return float(voice), float(whatsapp), float(sms), _money(overage)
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

    @staticmethod
    def _overage_charge(
        sub: SubscriptionRecord,
        metric_type: MetricType,
        quantity: Decimal,
        used_mins: Decimal,
        wa_msgs: Decimal,
        sms_msgs: Decimal,
    ) -> tuple[Decimal, Decimal]:
        spec = PLAN_CATALOG[sub.plan_code]
        rate = Decimal(0)
        remaining = Decimal(0)
        if metric_type == "voice_minute":
            rate = Decimal(str(spec["overage_rate_inr"]))
            remaining = max(Decimal(0), sub.included_voice_minutes - used_mins)
        elif metric_type in ("whatsapp_msg", "sms_msg"):
            rate_key = "whatsapp_overage_inr" if metric_type == "whatsapp_msg" else "sms_overage_inr"
            rate = Decimal(str(spec[rate_key]))
            remaining = max(Decimal(0), sub.included_notifications - wa_msgs - sms_msgs)
        amount = (max(Decimal(0), quantity - remaining) * rate).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        return rate if amount > 0 else Decimal(0), amount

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
        if not math.isfinite(quantity) or quantity <= 0 or quantity > 9_999_999_999.99:
            return None
        units = Decimal(str(quantity)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if not units:
            return None
        sub = self.get_or_create_subscription(client_id)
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
                cur.execute("SELECT * FROM tenant_subscriptions WHERE client_id = %s FOR UPDATE", (client_id,))
                locked = self._row_to_sub(cur.fetchone())
                used_mins, wa_msgs, sms_msgs, _ = self._postgres_period_totals(
                    cur, client_id, locked.current_period_start, locked.current_period_end
                )
                unit_rate, amount_inr = self._overage_charge(locked, metric_type, units, used_mins, wa_msgs, sms_msgs)
                now = datetime.now(UTC)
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
                        units,
                        unit_rate,
                        amount_inr,
                        idempotency_key,
                        json.dumps(meta),
                        now,
                    ),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_event(r) if r else None

        used_mins, wa_msgs, sms_msgs, _ = self._period_totals(
            client_id, sub.current_period_start, sub.current_period_end
        )
        rate, amount = self._overage_charge(
            sub, metric_type, units, Decimal(str(used_mins)), Decimal(str(wa_msgs)), Decimal(str(sms_msgs))
        )
        quantity, unit_rate, amount_inr = float(units), float(rate), float(amount)
        now = datetime.now(UTC)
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
        self, *, client_id: str, call_session_id: str, duration_seconds: int
    ) -> UsageEventRecord | None:
        billable_minutes = max(1, math.ceil(max(1, duration_seconds) / 60))
        return self.record_usage_event(
            client_id=client_id,
            metric_type="voice_minute",
            quantity=float(billable_minutes),
            idempotency_key=f"voice:{call_session_id}",
            metadata={"duration_seconds": duration_seconds, "call_session_id": call_session_id},
        )

    def get_client_usage_summary(self, client_id: str) -> dict[str, Any]:
        sub = self.get_or_create_subscription(client_id)
        spec = PLAN_CATALOG[sub.plan_code]
        voice_mins, wa_msgs, sms_msgs, overage_inr = self._period_totals(
            client_id, sub.current_period_start, sub.current_period_end
        )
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
                "razorpay_subscription_id": sub.razorpay_subscription_id,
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
                for e in self.list_usage_events(client_id, limit=25)
            ],
        }

    def should_failover_inbound(self, client_id: str) -> bool:
        summary = self.get_client_usage_summary(client_id)
        return bool(summary["usage"]["should_failover"])

    @staticmethod
    def _row_to_invoice(r: Any, *, is_sqlite: bool = False) -> InvoiceRecord:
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
            razorpay_payment_id=r["razorpay_payment_id"] or "",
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
                    system=True,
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
        razorpay_payment_id: str = "",
    ) -> InvoiceRecord:
        sub = self.get_or_create_subscription(client_id)
        p_start = period_start or sub.current_period_start.date().isoformat()
        p_end = period_end or sub.current_period_end.date().isoformat()
        subtotal_dec = Decimal(str(max(0.0, float(subtotal_inr)))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        gst_dec = (subtotal_dec * Decimal("0.18")).quantize(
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
                                subtotal_inr, gst_inr, total_inr, status, razorpay_payment_id, pdf_url, created_at
                            ) VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            RETURNING *
                            """,
                            (inv_id, inv_num, client_id, p_start, p_end, subtotal, gst, total, status, razorpay_payment_id, pdf_url, now),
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
                                subtotal_inr, gst_inr, total_inr, status, razorpay_payment_id, pdf_url, created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (inv_id, inv_num, client_id, p_start, p_end, subtotal, gst, total, status, razorpay_payment_id, pdf_url, now.isoformat()),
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
            razorpay_payment_id=razorpay_payment_id,
            pdf_url=pdf_url,
            created_at=now,
        )
        self._invoices.append(rec)
        return rec

    def list_invoices(self, client_id: str | None = None, limit: int = 50) -> list[InvoiceRecord]:
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    tenant_id=client_id, system=client_id is None,
                ) as conn,
                conn.cursor() as cur,
            ):
                if client_id:
                    cur.execute(
                        "SELECT * FROM invoices WHERE client_id = %s ORDER BY created_at DESC LIMIT %s",
                        (client_id, limit),
                    )
                else:
                    cur.execute("SELECT * FROM invoices ORDER BY created_at DESC LIMIT %s", (limit,))
                return [self._row_to_invoice(r) for r in cur.fetchall()]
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
                    system=True,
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

    def mark_invoice_paid(
        self, invoice_id: str, razorpay_payment_id: str = ""
    ) -> InvoiceRecord | None:
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    system=True,
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE invoices
                    SET status = 'paid',
                        razorpay_payment_id = CASE WHEN %s <> '' THEN %s ELSE razorpay_payment_id END
                    WHERE id = %s::uuid
                    RETURNING *
                    """,
                    (razorpay_payment_id, razorpay_payment_id, invoice_id),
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
                        razorpay_payment_id = CASE WHEN ? <> '' THEN ? ELSE razorpay_payment_id END
                    WHERE id = ?
                    """,
                    (razorpay_payment_id, razorpay_payment_id, invoice_id),
                )
                conn.commit()
                r = conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
                return self._row_to_invoice(r, is_sqlite=True) if r else None
        inv = self.get_invoice(invoice_id)
        if inv:
            inv.status = "paid"
            if razorpay_payment_id:
                inv.razorpay_payment_id = razorpay_payment_id
        return inv

    def attach_razorpay_subscription(
        self,
        *,
        client_id: str,
        customer_id: str,
        subscription_id: str,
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
                    SET razorpay_customer_id = %s, razorpay_subscription_id = %s, status = %s, updated_at = %s,
                        razorpay_event_created_at = CASE WHEN razorpay_subscription_id = %s
                                                        THEN razorpay_event_created_at ELSE 0 END
                    WHERE client_id = %s
                    RETURNING *
                    """,
                    (customer_id, subscription_id, status, now, subscription_id, client_id),
                )
                r = cur.fetchone()
                conn.commit()
                return self._row_to_sub(r)
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    UPDATE tenant_subscriptions
                    SET razorpay_customer_id = ?, razorpay_subscription_id = ?, status = ?, updated_at = ?
                    WHERE client_id = ?
                    """,
                    (customer_id, subscription_id, status, now.isoformat(), client_id),
                )
                conn.commit()
                r = conn.execute(
                    "SELECT * FROM tenant_subscriptions WHERE client_id = ?", (client_id,)
                ).fetchone()
                return self._row_to_sub(r)
        sub = self._subs[client_id]
        sub.razorpay_customer_id = customer_id
        sub.razorpay_subscription_id = subscription_id
        sub.status = status
        sub.updated_at = now
        return sub

    def get_by_razorpay_subscription_id(self, subscription_id: str) -> SubscriptionRecord | None:
        if not subscription_id:
            return None
        if self.is_postgres_enabled:
            with (
                pg_connection(
                    self._database_url,
                    row_factory=dict_row,
                    system=True,
                ) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM tenant_subscriptions WHERE razorpay_subscription_id = %s",
                    (subscription_id,),
                )
                r = cur.fetchone()
                return self._row_to_sub(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute(
                    "SELECT * FROM tenant_subscriptions WHERE razorpay_subscription_id = ?",
                    (subscription_id,),
                ).fetchone()
                return self._row_to_sub(r) if r else None
        return next(
            (s for s in self._subs.values() if s.razorpay_subscription_id == subscription_id),
            None,
        )

    def record_billing_alert_once(
        self,
        *,
        idempotency_key: str,
        client_id: str,
        alert_type: str,
        detail: str = "",
    ) -> bool:
        """Record an idempotent quota/dunning alert; returns True only on first emission."""
        now = datetime.now(UTC)
        alert_id = str(uuid4())
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=client_id) as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO billing_alerts (id, client_id, alert_type, idempotency_key, detail, created_at)
                    VALUES (%s::uuid, %s, %s, %s, %s, %s)
                    ON CONFLICT (idempotency_key) DO NOTHING
                    RETURNING id
                    """,
                    (alert_id, client_id, alert_type, idempotency_key, detail, now),
                )
                inserted = cur.fetchone() is not None
                conn.commit()
                return inserted
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO billing_alerts (id, client_id, alert_type, idempotency_key, detail, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (alert_id, client_id, alert_type, idempotency_key, detail, now.isoformat()),
                )
                conn.commit()
                return cur.rowcount > 0
        if idempotency_key in self._seen_alert_keys:
            return False
        self._seen_alert_keys.add(idempotency_key)
        self._alerts.append(
            {
                "id": alert_id,
                "client_id": client_id,
                "alert_type": alert_type,
                "idempotency_key": idempotency_key,
                "detail": detail,
                "created_at": now.isoformat(),
            }
        )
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
            with pg_connection(self._database_url, system=True) as conn, conn.cursor() as cur:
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

    def apply_razorpay_event(
        self,
        *,
        subscription_id: str,
        event_key: str,
        event_name: str,
        event_created_at: int,
        status: SubscriptionStatus,
        charge: RazorpayCharge | None = None,
    ) -> tuple[str, str]:
        """Apply a provider event and its idempotency record in one transaction."""
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, system=True, row_factory=dict_row) as conn:
                return self._apply_razorpay_db(
                    conn.execute, subscription_id, event_key, event_name, event_created_at, status, charge
                )
        if self.is_sqlite_enabled:
            with closing(self._sqlite_conn()) as conn, conn:
                conn.execute("BEGIN IMMEDIATE")
                columns = conn.execute("PRAGMA table_info(tenant_subscriptions)").fetchall()
                if not any(column["name"] == "razorpay_event_created_at" for column in columns):
                    conn.execute(
                        "ALTER TABLE tenant_subscriptions "
                        "ADD COLUMN razorpay_event_created_at INTEGER NOT NULL DEFAULT 0"
                    )

                def execute(query: str, params: tuple) -> sqlite3.Cursor:
                    return conn.execute(query.replace("%s", "?").removesuffix(" FOR UPDATE"), params)

                return self._apply_razorpay_db(
                    execute, subscription_id, event_key, event_name, event_created_at, status, charge
                )
        with self._razorpay_lock:
            sub = self.get_by_razorpay_subscription_id(subscription_id)
            if sub is None:
                return "", "unknown_subscription"
            if f"wh:{event_key}" in self._seen_alert_keys:
                return sub.client_id, "duplicate"
            if charge:
                invoice = self._reconcile_razorpay_charge(charge, sub.client_id, self._invoices)
                if invoice is not None:
                    invoice.status = "paid"
                    invoice.razorpay_payment_id = charge.payment_id
            previous_time = self._razorpay_event_times.get(subscription_id, 0)
            if self._advances_subscription(sub.status, status, previous_time, event_created_at):
                sub.status = status
                self._razorpay_event_times[subscription_id] = event_created_at
            self.record_webhook_event_once(provider="razorpay", idempotency_key=event_key, event_name=event_name)
            return sub.client_id, "applied"

    @staticmethod
    def _advances_subscription(
        current_status: str, next_status: str, previous_time: int, event_time: int
    ) -> bool:
        return current_status != "cancelled" and (
            event_time > previous_time or (event_time == previous_time and next_status == "cancelled")
        )

    @staticmethod
    def _reconcile_razorpay_charge(
        charge: RazorpayCharge, client_id: str, invoices: list[InvoiceRecord]
    ) -> InvoiceRecord | None:
        for inv in invoices:
            if inv.razorpay_payment_id == charge.payment_id:
                if inv.client_id == client_id and inv.status == "paid" and charge.matches(inv):
                    return None
                raise PaymentReconciliationRequired("Payment reference is associated with another invoice.")
        matched = [
            inv for inv in invoices
            if inv.client_id == client_id and inv.status == "issued" and charge.matches(inv)
        ]
        if len(matched) != 1:
            raise PaymentReconciliationRequired("The charge needs one issued invoice for the exact period and amount.")
        return matched[0]

    def _apply_razorpay_db(
        self,
        execute: Callable,
        subscription_id: str,
        event_key: str,
        event_name: str,
        event_created_at: int,
        status: SubscriptionStatus,
        charge: RazorpayCharge | None,
    ) -> tuple[str, str]:
        sub = execute(
            "SELECT client_id, status, razorpay_event_created_at FROM tenant_subscriptions "
            "WHERE razorpay_subscription_id = %s FOR UPDATE",
            (subscription_id,),
        ).fetchone()
        if sub is None:
            return "", "unknown_subscription"
        client_id = sub["client_id"]
        now = datetime.now(UTC).isoformat()
        received = execute(
            "INSERT INTO webhook_events (id, provider, idempotency_key, event_name, created_at) "
            "VALUES (%s, 'razorpay', %s, %s, %s) ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
            (str(uuid4()), event_key, event_name, now),
        ).fetchone()
        if received is None:
            return client_id, "duplicate"
        if charge:
            rows = execute(
                "SELECT * FROM invoices WHERE razorpay_payment_id = %s "
                "OR (client_id = %s AND period_start = %s AND period_end = %s AND status = 'issued') FOR UPDATE",
                (charge.payment_id, client_id, charge.period_start, charge.period_end),
            ).fetchall()
            invoices = [self._row_to_invoice(row, is_sqlite=self.is_sqlite_enabled) for row in rows]
            invoice = self._reconcile_razorpay_charge(charge, client_id, invoices)
            if invoice is not None:
                execute(
                    "UPDATE invoices SET status = 'paid', razorpay_payment_id = %s WHERE id = %s",
                    (charge.payment_id, invoice.id),
                )
        if self._advances_subscription(sub["status"], status, sub["razorpay_event_created_at"], event_created_at):
            execute(
                "UPDATE tenant_subscriptions SET status = %s, razorpay_event_created_at = %s, "
                "updated_at = %s WHERE client_id = %s",
                (status, event_created_at, now, client_id),
            )
        return client_id, "applied"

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
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=None if cid == "*" else cid, system=cid == "*") as conn,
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
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id, system=client_id is None) as conn,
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
