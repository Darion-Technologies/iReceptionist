# Post-call WhatsApp brochures

In **Integrations & Tools → WhatsApp Business & Delivery Receipts → Post-call WhatsApp brochure**, a workspace owner or manager connects a Meta business phone, activates it with its six-digit two-step verification PIN, and saves an approved message template with a PDF. Superadmins can configure any workspace.

## AWS and Meta setup

1. Point `DATABASE_URL` at the application’s RDS PostgreSQL database. Apply the repository migrations through [019_whatsapp_brochures.sql](../migrations/019_whatsapp_brochures.sql). Migration 019 defines the tenant connection and delivery queue, with row-level policies and foreign keys to the existing call and lead records. Use the application’s restricted PostgreSQL role and an RDS TLS connection with certificate verification. Confirm the AWS project’s assigned Region in AWS Settings under **View all projects → Overview → Additional Info → Region**.
2. Set `WHATSAPP_BROCHURE_KMS_KEY_ID` to a symmetric KMS key ARN. Grant the API workload `kms:Encrypt` and `kms:Decrypt` on that key in IAM and the key policy. The encryption context includes the tenant, WABA and phone-number IDs. [AWS KMS encryption context](https://docs.aws.amazon.com/kms/latest/developerguide/encrypt_context.html)
3. For file uploads, set `WHATSAPP_BROCHURE_S3_BUCKET` to a private bucket in the assigned Region. Set the SDK Region through the workload environment or AWS configuration. Grant the API workload `s3:PutObject`, `s3:GetObject`, and `s3:DeleteObject` under `whatsapp-brochures/*`. Every send uses a fresh one-hour signed URL. Replaced objects remain in S3 so outstanding links can still be fetched. When removing unreferenced objects, allow outstanding links to expire first. A workspace using a PDF link should supply a stable public HTTPS URL that returns the PDF directly.
4. Configure the Meta app as a Tech Provider with Embedded Signup v4 and the `whatsapp_business_management` and `whatsapp_business_messaging` permissions. Add the HTTPS dashboard domain and the dashboard redirect URL in Facebook Login for Business. Set `META_WHATSAPP_APP_ID`, `META_WHATSAPP_APP_SECRET`, `META_WHATSAPP_EMBEDDED_SIGNUP_CONFIG_ID`, and `META_WHATSAPP_VERIFY_TOKEN`. Configure the business token lifetime in Meta. The app records any expiry Meta returns and requires reconnection when access expires or is revoked. [Meta Embedded Signup](https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/implementation)
5. In Meta, configure the `whatsapp_business_account` callback at `https://ireceptionist.darion.in/webhooks/whatsapp/status` and enable `messages` and `account_update`. iReceptionist subscribes the app to each selected WABA during exchange. The tenant sets up WhatsApp billing and approves the brochure template in WhatsApp Manager. The default Cloud API signup flow uses a business phone and requires activation. [Meta Tech Provider onboarding](https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/onboarding-customers-as-a-tech-provider)
6. Set `WHATSAPP_BROCHURE_GRAPH_VERSION` on the API and voice worker. It defaults to the requested `v21.0`, which Meta lists through January 21, 2027. Test and switch to a supported version before that date. [Graph API version schedule](https://developers.facebook.com/docs/graph-api/changelog/versions/)

## Template and delivery

Create a template with a **Document** header and positional body fields. Map `{{1}}` to the caller’s name, `{{2}}` to the confirmed visit time, and `{{3}}` to the captured listing details. The lead supplies the recipient and the recorded listing preferences and budget. A confirmed booking from the same call supplies the visit and project. Without a confirmed visit, the second parameter reads “No visit booked”. A bare ten-digit number is interpreted as an Indian number. Include the country code in international numbers. The API validates the translated template at configuration time and again before sending.

The voice worker queues the brochure after a completed inbound qualification or qualifying missed-call callback with explicit caller consent. The API processes the shared RDS queue. It checks opt-outs at send time and retries rate-limited jobs with a bounded delay. A send timeout or worker crash after claiming a job leaves the outcome unknown. A later Meta receipt can resolve it, and the worker avoids an automatic duplicate send. The Leads dashboard shows the latest state when it refreshes.

## API

The first four routes require a signed-in workspace owner, manager or superadmin.

| Method and path | Request |
| --- | --- |
| GET `/api/v1/clients/{client_id}/whatsapp/brochure` | Public SDK settings and the workspace’s connection status |
| POST `/api/v1/clients/{client_id}/whatsapp/brochure/exchange` | JSON with `code`, `waba_id`, and `phone_number_id` from Embedded Signup |
| POST `/api/v1/clients/{client_id}/whatsapp/brochure/register` | JSON with the six-digit `pin`; use an empty object to retry webhook subscription for an already activated phone |
| PUT `/api/v1/clients/{client_id}/whatsapp/brochure` | Multipart form with `template_name`, `template_language`, and either `media_url` or `pdf` (up to 15 MB). Omit both PDF fields to keep the current document |
| POST `/webhooks/ireceptionist/post-call` | Optional signed entry point for a trusted qualification producer |
| GET/POST `/webhooks/whatsapp/status` | Meta verification challenge and signed message receipts |

Set `WHATSAPP_BROCHURE_POST_CALL_SECRET` only if an external qualification producer will call the post-call endpoint. Send `X-iReceptionist-Timestamp` as Unix seconds and `X-iReceptionist-Signature` as `sha256=` followed by the hex HMAC-SHA256 of the timestamp, a literal period, and the raw body. Requests must be within five minutes. The producer attests the caller’s opt-in, and the API resolves phone and qualification details from the existing tenant’s completed call and lead. Repeated events for an eligible call return the same delivery job.

```json
{
  "tenant_id": "example_workspace",
  "call_session_id": "da3be9f8-a7d6-4f97-98c4-ad38facaffd2",
  "lead_id": "0e28ef53-94d0-4b54-bd25-d85f036b7cdf",
  "whatsapp_brochure_opt_in": true
}
```
