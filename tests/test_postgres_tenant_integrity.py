"""PostgreSQL policy and booking integrity checks with disposable data."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from os import environ
from threading import Barrier
from uuid import uuid4

import pytest

from ireceptionist.integrations.billing_storage import (
    BillingStorage,
    PaymentReconciliationRequired,
    RazorpayCharge,
)
from ireceptionist.integrations.pg_pool import pg_connection
from ireceptionist.integrations.storage import BookingConflictError, CallStorage


@pytest.fixture
def postgres_url() -> str:
    dsn = environ.get("DATABASE_URL", "").strip()
    if not dsn:
        pytest.skip("Disposable PostgreSQL DATABASE_URL is required.")
    return dsn


def test_postgres_tenant_scope_for_call_transcripts(postgres_url: str) -> None:
    tenant_a = f"policy_a_{uuid4().hex}"
    tenant_b = f"policy_b_{uuid4().hex}"
    tenants = [tenant_a, tenant_b]
    try:
        with pg_connection(postgres_url) as conn, conn.cursor() as cur:
            for tenant in tenants:
                cur.execute(
                    "INSERT INTO call_sessions (client_id, room_name) VALUES (%s, %s) RETURNING id",
                    (tenant, tenant),
                )
                (call_id,) = cur.fetchone()
                cur.execute(
                    "INSERT INTO call_transcripts (call_session_id, speaker, content) VALUES (%s, 'agent', %s)",
                    (call_id, tenant),
                )
        for tenant in (None, "", tenant_a, tenant_b):
            with pg_connection(postgres_url, tenant_id=tenant) as conn, conn.cursor() as cur:
                cur.execute("SET LOCAL ROLE irecep_app")
                cur.execute("SELECT client_id FROM call_sessions WHERE client_id = ANY(%s)", (tenants,))
                assert cur.fetchall() == ([(tenant,)] if tenant else [])
                cur.execute("SELECT content FROM call_transcripts WHERE content = ANY(%s)", (tenants,))
                assert cur.fetchall() == ([(tenant,)] if tenant else [])
        with pg_connection(postgres_url, system=True) as conn, conn.cursor() as cur:
            cur.execute("SET LOCAL ROLE irecep_system")
            cur.execute("SELECT content FROM call_transcripts WHERE content = ANY(%s) ORDER BY content", (tenants,))
            assert cur.fetchall() == [(tenant_a,), (tenant_b,)]
    finally:
        with pg_connection(postgres_url) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM call_sessions WHERE client_id = ANY(%s)", (tenants,))


def test_postgres_serializes_competing_booking_reservations(postgres_url: str) -> None:
    tenant = f"booking_{uuid4().hex}"
    storage = CallStorage(database_url=postgres_url)
    start = datetime.now(UTC) + timedelta(days=3)
    barrier = Barrier(2)

    def reserve() -> str:
        barrier.wait(timeout=5)
        try:
            storage.reserve_booking(
                client_id=tenant,
                project_name="Audit scheduling",
                scheduled_start=start,
                scheduled_end=start + timedelta(minutes=45),
            )
        except BookingConflictError:
            return "conflict"
        return "reserved"

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: reserve(), range(2)))
        assert sorted(results) == ["conflict", "reserved"]
        assert len(storage.list_bookings(client_id=tenant)) == 1
    finally:
        with pg_connection(postgres_url) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM site_visit_bookings WHERE client_id = %s", (tenant,))


def test_postgres_atomic_payment_reconciliation_and_duplicate_delivery(postgres_url: str) -> None:
    tag = uuid4().hex
    tenant = f"finance_{tag}"
    subscription_id = f"sub_{tag}"
    payment_id = f"pay_{tag}"
    event_key = f"rzp:payment:{payment_id}"
    storage = BillingStorage(database_url=postgres_url)

    def apply(charge: RazorpayCharge, created_at: int = 1770000000) -> tuple[str, str]:
        return storage.apply_razorpay_event(
            subscription_id=subscription_id,
            event_key=event_key,
            event_name="subscription.charged",
            event_created_at=created_at,
            status="active",
            charge=charge,
        )

    try:
        storage.attach_razorpay_subscription(
            client_id=tenant, customer_id=f"cust_{tag}", subscription_id=subscription_id,
            status="trialing",
        )
        issued = storage.create_invoice(client_id=tenant, subtotal_inr=523.77)
        amount = int(Decimal(str(issued.total_inr)) * 100)
        wrong_amount = RazorpayCharge(payment_id, amount + 100, issued.period_start, issued.period_end)
        with pytest.raises(PaymentReconciliationRequired, match="exact period and amount"):
            apply(wrong_amount)
        assert storage.get_or_create_subscription(tenant).status == "trialing"
        assert storage.get_invoice(issued.id).status == "issued"

        charge = RazorpayCharge(payment_id, amount, issued.period_start, issued.period_end)
        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(apply, [charge, charge]))
        assert sorted(outcomes) == [(tenant, "applied"), (tenant, "duplicate")]
        invoices = storage.list_invoices(client_id=tenant)
        assert [(invoice.id, invoice.status, invoice.razorpay_payment_id) for invoice in invoices] == [
            (issued.id, "paid", payment_id)
        ]
        storage.apply_razorpay_event(
            subscription_id=subscription_id,
            event_key=f"rzp:stale:{tag}",
            event_name="subscription.pending",
            event_created_at=1760000000,
            status="past_due",
        )
        assert storage.get_or_create_subscription(tenant).status == "active"
    finally:
        with pg_connection(postgres_url) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM invoices WHERE client_id = %s", (tenant,))
            cur.execute("DELETE FROM tenant_subscriptions WHERE client_id = %s", (tenant,))
            cur.execute("DELETE FROM webhook_events WHERE idempotency_key IN (%s, %s)", (event_key, f"rzp:stale:{tag}"))
