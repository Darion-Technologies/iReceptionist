"""Tenant-scoped PostgreSQL settings and the durable brochure delivery queue."""

from __future__ import annotations

import re
from typing import Any

from psycopg.rows import dict_row

from ireceptionist.integrations.messaging import visit_reference, visit_status_label
from ireceptionist.integrations.pg_pool import pg_connection
from ireceptionist.integrations.telephony_storage import format_e164


class BrochureStorage:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url

    def execute(
        self, client_id: str, query: str, params: tuple = ()
    ) -> list[dict[str, Any]]:
        with pg_connection(
            self.database_url, tenant_id=client_id, row_factory=dict_row
        ) as conn:
            rows = conn.execute(query, params).fetchall()
            conn.commit()
            return rows

    def config(self, client_id: str) -> dict[str, Any] | None:
        rows = self.execute(
            client_id,
            "SELECT * FROM tenant_whatsapp_brochures WHERE client_id = %s",
            (client_id,),
        )
        return rows[0] if rows else None

    def enqueue(
        self, client_id: str, call_id: str, lead_id: str
    ) -> dict[str, Any] | None:
        # Use qualification and booking records from this call, never a caller-supplied payload.
        rows = self.execute(
            client_id,
            """
            SELECT l.caller_phone, l.caller_name, l.asset_category, l.budget_min_inr,
                   l.budget_max_inr, l.preferred_locations, b.project_name, b.scheduled_start,
                   b.id AS booking_id, b.confirmation_status
              FROM qualified_leads l
              JOIN call_sessions c ON c.id = l.call_session_id AND c.client_id = l.client_id
              JOIN tenant_whatsapp_brochures cfg ON cfg.client_id = l.client_id
              JOIN tenants t ON t.client_id = l.client_id AND t.is_active
              LEFT JOIN LATERAL (
                SELECT id, project_name, scheduled_start, confirmation_status FROM site_visit_bookings
                 WHERE client_id = l.client_id AND call_session_id = c.id
                   AND confirmation_status IN ('confirmed', 'rescheduled', 'reconciliation_required')
                 ORDER BY created_at DESC LIMIT 1
              ) b ON TRUE
             WHERE l.client_id = %s AND c.id = %s AND l.id = %s AND c.ended_at IS NOT NULL
               AND (COALESCE(c.metadata->>'direction', 'inbound') = 'inbound'
                    OR c.metadata->>'purpose' = 'missed_call_callback')
               AND COALESCE(c.metadata->>'source', '') <> 'web_demo'
               AND COALESCE(t.config_json #>> '{integrations,whatsapp_enabled}', 'true') = 'true'
               AND cfg.webhook_status = 'subscribed' AND cfg.phone_registered
               AND cfg.brochure_template_name <> ''
               AND (cfg.brochure_media_url <> '' OR cfg.brochure_s3_key <> '')
            """,
            (client_id, call_id, lead_id),
        )
        if not rows:
            return None
        lead = rows[0]
        phone = re.sub(r"[\s().-]", "", lead["caller_phone"])
        if not re.fullmatch(r"(?:\+[1-9][0-9]{7,14}|[1-9][0-9]{9,14})", phone):
            return None
        budget = "–".join(
            f"₹{value:,}"
            for value in dict.fromkeys([lead["budget_min_inr"], lead["budget_max_inr"]])
            if value is not None
        )
        listing = ", ".join(
            filter(
                None,
                [
                    lead["project_name"],
                    lead["asset_category"].replace("_", " "),
                    ", ".join(lead["preferred_locations"]),
                    f"Budget {budget}" if budget else "",
                ],
            )
        )
        slot = lead["scheduled_start"]
        if slot:
            visit_text = (
                f"{visit_status_label(lead['confirmation_status'])} · "
                f"ID {visit_reference(str(lead['booking_id']))} · "
                f"{slot.strftime('%d %b %Y %H:%M %Z')}"
            )
        else:
            visit_text = "No visit booked"
        params = [
            lead["caller_name"] or "there",
            visit_text,
            listing or "Your enquiry",
        ]
        jobs = self.execute(
            client_id,
            """
            INSERT INTO whatsapp_brochure_jobs (client_id, call_session_id, lead_id, recipient, body_params)
            VALUES (%s, %s, %s, %s, %s) ON CONFLICT (client_id, call_session_id) DO NOTHING
            RETURNING id, status
            """,
            (
                client_id,
                call_id,
                lead_id,
                format_e164(
                    phone, default_country_code="" if phone.startswith("+") else "91"
                ).lstrip("+"),
                [" ".join(value.split())[:300] or "—" for value in params],
            ),
        )
        if not jobs:
            jobs = self.execute(
                client_id,
                """
                SELECT id, status FROM whatsapp_brochure_jobs WHERE client_id = %s AND call_session_id = %s
                """,
                (client_id, call_id),
            )
        return jobs[0] if jobs else None

    def claim(self) -> dict[str, Any] | None:
        self.execute(
            "*",
            """
            UPDATE whatsapp_brochure_jobs SET status = 'unknown', error_code = 'send_outcome_unknown',
                   updated_at = NOW()
             WHERE status = 'sending' AND updated_at < NOW() - INTERVAL '5 minutes'
            RETURNING id
            """,
        )
        rows = self.execute(
            "*",
            """
            WITH due AS (
                SELECT id FROM whatsapp_brochure_jobs
                 WHERE status = 'queued' AND next_attempt_at <= NOW()
                 ORDER BY next_attempt_at LIMIT 1 FOR UPDATE SKIP LOCKED
            )
            UPDATE whatsapp_brochure_jobs j SET status = 'sending', updated_at = NOW(),
                attempts = attempts + 1
            FROM due WHERE j.id = due.id RETURNING j.*
            """,
        )
        return rows[0] if rows else None

    def finish(
        self,
        job: dict,
        status: str,
        *,
        error: str = "",
        message_id: str | None = None,
        retry_in: int = 0,
    ) -> None:
        self.execute(
            job["client_id"],
            """
            UPDATE whatsapp_brochure_jobs SET status = %s, error_code = %s,
                   provider_message_id = COALESCE(%s, provider_message_id),
                   next_attempt_at = NOW() + %s * INTERVAL '1 second', updated_at = NOW()
             WHERE id = %s AND status = 'sending' RETURNING id
            """,
            (status, error, message_id, retry_in, job["id"]),
        )

    def receipt(
        self,
        waba_id: str,
        phone_id: str,
        message_id: str,
        job_id: str | None,
        status: str,
        timestamp: int,
        error: str,
    ) -> bool:
        # Opaque callback data also correlates receipts that arrive before the HTTP send response.
        rows = self.execute(
            "*",
            """
            UPDATE whatsapp_brochure_jobs SET
                provider_message_id = COALESCE(provider_message_id, %(message)s),
                delivery_timestamps = delivery_timestamps || jsonb_build_object(%(status)s::text,
                    GREATEST(%(timestamp)s, (delivery_timestamps->>%(status)s)::bigint)),
                status = CASE
                    WHEN %(status)s = 'read' THEN 'read'
                    WHEN %(status)s = 'delivered' AND status <> 'read' THEN 'delivered'
                    WHEN %(status)s = 'failed' AND status NOT IN ('delivered','read') THEN 'failed'
                    WHEN %(status)s = 'sent' AND status IN ('sending','unknown','accepted') THEN 'sent'
                    ELSE status END,
                error_code = CASE
                    WHEN %(status)s = 'failed' AND status NOT IN ('delivered','read') THEN %(error)s
                    WHEN %(status)s IN ('read','delivered') OR
                        (%(status)s = 'sent' AND status IN ('sending','unknown','accepted')) THEN ''
                    ELSE error_code END,
                updated_at = NOW()
            WHERE waba_id = %(waba)s AND phone_number_id = %(phone)s
              AND (provider_message_id = %(message)s OR (provider_message_id IS NULL AND id = %(job)s))
              AND status IN ('sending','unknown','accepted','sent','failed','delivered','read')
            RETURNING id
            """,
            {
                "message": message_id,
                "status": status,
                "timestamp": timestamp,
                "waba": waba_id,
                "phone": phone_id,
                "job": job_id,
                "error": error,
            },
        )
        return bool(rows)

    def lead_statuses(
        self, client_id: str | None, lead_ids: list[str]
    ) -> dict[str, str]:
        if not lead_ids:
            return {}
        rows = self.execute(
            client_id or "*",
            """
            SELECT DISTINCT ON (lead_id) lead_id, status FROM whatsapp_brochure_jobs
             WHERE lead_id = ANY(%s::uuid[]) ORDER BY lead_id, created_at DESC
            """,
            (lead_ids,),
        )
        return {str(row["lead_id"]): row["status"] for row in rows}
