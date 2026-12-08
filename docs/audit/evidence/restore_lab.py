import json
import os
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from ireceptionist.config.loader import load_client_config
from scripts.backup_restore_verify import verify_backup_and_restore

source_dsn = os.environ["AUDIT_SOURCE_DSN"]
restore_dsn = os.environ["AUDIT_RESTORE_DSN"]
tenants = ("bb_restore_alpha", "bb_restore_beta")
base = load_client_config("darion_demo_realty", Path("configs/clients"))

def snapshot(dsn):
    with psycopg.connect(dsn) as conn:
        counts = conn.execute(
            "SELECT (SELECT count(*) FROM tenants WHERE client_id = ANY(%s)), "
            "(SELECT count(*) FROM call_sessions WHERE client_id = ANY(%s)), "
            "(SELECT count(*) FROM call_transcripts WHERE call_session_id IN "
            "(SELECT id FROM call_sessions WHERE client_id = ANY(%s))), "
            "(SELECT count(*) FROM invoices WHERE client_id = ANY(%s)), "
            "(SELECT sum(total_inr)::text FROM invoices WHERE client_id = ANY(%s))",
            (list(tenants),) * 5,
        ).fetchone()
        return list(counts)

if os.environ.get("AUDIT_SEED") == "1":
    with psycopg.connect(source_dsn) as conn:
        for tenant in tenants:
            config = base.model_copy(update={"client_id": tenant})
            conn.execute("INSERT INTO tenants (client_id, config_json) VALUES (%s, %s)",
                         (tenant, Jsonb(config.model_dump(mode="json"))))
            call_id = conn.execute(
                "INSERT INTO call_sessions (client_id, room_name) VALUES (%s, %s) RETURNING id",
                (tenant, tenant),
            ).fetchone()[0]
            conn.execute("INSERT INTO call_transcripts (call_session_id, speaker, content) VALUES (%s, 'caller', 'Synthetic audit call')", (call_id,))
            conn.execute(
                "INSERT INTO invoices (invoice_number, client_id, period_start, period_end, subtotal_inr, gst_inr, total_inr, status) "
                "VALUES (%s, %s, DATE '2026-11-01', DATE '2026-12-01', 1000, 180, 1180, 'issued')",
                (tenant, tenant),
            )
else:
    report = verify_backup_and_restore(source_dsn, restore_dsn=restore_dsn)
    before, after = snapshot(source_dsn), snapshot(restore_dsn)
    assert before == after == [2, 2, 2, 2, "2360.00"], (before, after)
    with psycopg.connect(restore_dsn) as conn:
        conn.execute("SET LOCAL ROLE irecep_app")
        conn.execute("SELECT set_config('app.current_client_id', %s, true)", (tenants[0],))
        visible = conn.execute("SELECT client_id FROM call_sessions WHERE client_id = ANY(%s)", (list(tenants),)).fetchall()
        assert visible == [(tenants[0],)], visible
    print(json.dumps({**report, "fixture_counts": after[:4], "fixture_invoice_total_inr": after[4], "scoped_restored_call_rows": len(visible)}))
