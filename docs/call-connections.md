# Call recordings and CRM connections

## First run without a CRM account

Open **Integrations → Preview a sample CRM handoff** to inspect a synthetic lead. The preview sends nothing. Leave the destination disconnected to keep using the existing Leads, Calls and Schedule panels. The preview illustrates a handoff and does not test provider authentication.

Apply the [database upgrades](#upgrades-and-recovery) first. Deploy the API, voice worker and dashboard together. Set `AUTH_MODE=enforced`, `PUBLIC_BASE_URL`, a strong stable `CREDENTIAL_ENCRYPTION_KEY` and `CALL_CONNECTIONS_ENABLED=true` on both services. The encryption key falls back to the authentication session secret. Changing the key requires re-encrypting archives and credentials and rebuilding CRM phone indexes. The feature flag defaults off. With it off, the existing LiveKit recording behavior is unchanged.

A workspace owner or manager selects retention and recording in **Integrations**. CRM delivery is independent. Enable recording in the LiveKit project as well. If the job has recording disabled the worker leaves it disabled. Recording starts at session start, with an announcement in the opening greeting. Only enable it for calls already authorized for recording. This version does not collect verbal consent or support pausing mid-call. When the feature is enabled, tenants without archive opt-in request audio recording off from the SDK. Check project-level LiveKit data settings separately.

Make a synthetic call. Open **Calls → Load recording** after it ends. The player uses Ogg Opus. Waveform analysis decodes the recording in the browser. Two-channel controls assume caller on channel 1 and agent on channel 2. Transcript jumps use saved event timestamps, so they can land near the end of a spoken turn.

## Storage

The default archive uses the shared `data/private-recordings` directory in the production Compose volume. Both containers need the same path, key and file permissions. Each file is encrypted with AES-GCM and authenticated with the tenant and call identity. The local backend accepts up to 20 MB per file and stops new writes below 1.5 GB of free disk. Monitor free space. Use S3 for larger deployments.

For S3 set `RECORDING_BUCKET` and configure the AWS region and role for both services. Block public access and allow only GetObject, PutObject and DeleteObject under `calls/`. Enable GET and HEAD CORS for the exact dashboard origin and Range requests. Configure lifecycle cleanup for noncurrent versions if versioning is enabled. Keep the same bucket while remote archives exist. Playback links expire after ten minutes. The download option controls the explicit download button. Anyone authorized to listen can capture the audio.

Erasing or deleting a call removes application access. The API worker checks for orphaned and expired files every minute in batches of 50. Previously issued S3 links may work until the object is deleted or the URL expires. Existing LiveKit copies and external CRM data have their own deletion policies.

## LiveKit history

Set `LIVEKIT_CLOUD_PROJECT` and `LIVEKIT_SESSION_TOKEN` on the server for [Cloud session access](https://docs.livekit.io/reference/api/projects/sessions/observability/). Use an authorized Cloud admin session, refresh it when expired and keep it out of the browser. The normal LiveKit API key and secret do not supply this session.

Import eligible calls from Integrations. The queue uses the shorter of 30 days and configured retention. Older rows require a single exact room-name match near call start. New calls store the room SID. The API can retry missing recordings five times at five-minute intervals. An absent session, expired recording or disabled Cloud recording cannot be recovered by this path.

## CRM delivery

Choose one destination per workspace. Credentials are stored encrypted. Saving recording preferences preserves queued deliveries. A change to the provider, credentials, destination or mapping starts a new revision. Review pending and skipped deliveries from earlier revisions before changing destinations. Tokens need manual renewal. Use sandbox accounts to verify destination fields before sending actual calls.

| Destination | Required configuration |
| --- | --- |
| HubSpot | Bearer token with contact write permissions and a unique external phone property. Populate this property on existing contacts before enabling upsert. |
| Zoho CRM | Access token, region suffix and Phone configured as a duplicate-check field. Map required lead fields for your layout. |
| Sell.Do | Bearer token and field names accepted by the tenant's leads endpoint. |
| LeadSquared | Regional API hostname and access key plus secret separated by a colon. |
| Google Sheets | Access token with Sheets write permission and spreadsheet ID. Appends call ID, phone, then mapped source fields in order. With no mapping the remaining columns are name, summary, score and review. |
| Signed webhook | HTTPS POST destination and a random signing secret of at least 24 characters. Use a receiver or automation platform to adapt other CRMs. |

Each completed non-demo call queues a delivery. Field mapping is a JSON object from source key to provider field name. Available keys include `call_id`, `phone`, `called_at`, `duration_seconds`, `language`, `summary`, `review`, `score`, confirmed discovery fields, and latest `appointment_project`, `appointment_time`, `appointment_status`. Map only fields the integration may overwrite. The review URL opens the authenticated dashboard. No audio or signed playback URLs are included.

Webhook deliveries contain `event`, `id` and `data`. Validate the lowercase hex HMAC-SHA256 in `X-Signature` over `X-Event-Time` followed by a period and the raw request body. Reject stale timestamps and deduplicate by event and ID. Handle `connection.test` without creating leads. Live deliveries use `call.completed`. The worker retries failed deliveries up to five attempts. Sheets append failures require manual review before retrying due to possible duplicate rows.

## Incoming CRM updates

Send HTTPS POST requests to `/api/v1/clients/{tenant}/crm-context` with `Authorization: Bearer <workspace inbound key>`. Use a separate randomly generated inbound key with at least 32 characters.

```json
{"phone":"+12025550100","language":"te-IN","owner":"Team A","interests":"Two bedrooms","do_not_contact":true}
```

Omitted fields retain existing values. Stored context is encrypted and available for later calls. A contact marked closed or do-not-contact suppresses manual outbound calls and customer recovery workflows while this integration is enabled. Ensure the source CRM sends suppression updates. Send a callback request only for an open, consenting contact with `callback_requested` and `voice_consent` both true, a unique `event_id`, E.164 phone and optional `delay_minutes`. This submits a voice workflow through the existing calling-hours and policy checks. Test in an isolated environment with mocked telephony. Keep suppression controls active until outstanding workflows have been reviewed.

## Upgrades and recovery

Pause writers and retain a database snapshot, a matching encrypted recording directory and a separately secured copy of the encryption key. Use the same PostgreSQL major version for dump, restore and server. Test recovery on an isolated host with outbound delivery disabled.

1. Verify the target in `DATABASE_URL`. For an existing untracked schema, compare each applied migration with the database and deployment records. Only if 001 through 020 are already applied, run `uv run python -m scripts.migrate_supabase --schema-only --baseline-through 20` once. Substitute the verified number if different. The baseline trusts your review. Append `--allow-local` for a verified non-Supabase host.
2. For fresh and tracked installations run `uv run python -m scripts.migrate_supabase --schema-only`. Repeat to confirm no migrations remain. Leave checksummed files unchanged. Apply 021 through 023 before starting the updated services.
3. In staging, archive a synthetic Ogg Opus call. Copy the encrypted directory into an isolated restore location. Set `RECORDING_DIRECTORY` to that copy and supply the original key from separate storage. With the staging source in `DATABASE_URL`, run `uv run python -m scripts.backup_restore_verify --restore-dsn "$EMPTY_SCRATCH_DSN" --verify-local-audio "$TENANT" "$CALL_ID"`. Require both restore and recording flags to be true. Repeat with a missing file and an incorrect key, omitting the restore option. Both checks must fail.
4. Point the isolated app at the restored database. Verify authorized playback, erase the synthetic call, run cleanup and check that playback and queued exports are gone. Investigate low space and failed recordings in Integrations. A database dump alone excludes local audio.
5. If rollout fails, keep workers paused. Restore the matching snapshot and files into a separate environment, reapply subsequent erasures and reconcile any external sends or calendar changes before routing traffic back. For uncertain billing sends, verify provider evidence before using `reconcile_billing_alert`. Unresolved calendar moves can hold both time slots until reconciled.
