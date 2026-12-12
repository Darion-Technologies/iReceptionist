# Local staging

The stack runs the current workspace build on [localhost:8417](http://localhost:8417) with enforced authentication, its own PostgreSQL database, and a single synthetic tenant. The API is bound to loopback. The database has no host port and applies the project migrations when its volume is first initialized.

## Start the stack

Copy `staging.env.example` to the Git-ignored `secrets/staging/staging.env`. Set unique values for the database password, authentication secret, and staging administrator credentials. Use a URL-safe database password and leave unrelated provider credentials blank. Create `secrets/staging/provider/` for any credential files used by this environment.

Run from the repository root:

```bash
docker compose --env-file secrets/staging/staging.env -f docker-compose.staging.yml up -d --build --wait api
```

Use [the staging booking page](http://localhost:8417/book/ireceptionist_staging) and [the staging voice demo](http://localhost:8417/demo/ireceptionist_staging). The root `/demo` shortcut belongs to the default demo tenant, so use the staging-specific route.

## Start the staged frontend and invoice release

The local Compose override selects the current staging API image and its invoice supplier display name. Use it to start the release with the existing database and voice worker.

```bash
docker compose --env-file secrets/staging/staging.env -f docker-compose.staging.yml -f secrets/staging/ui.compose.yml --profile voice up -d --no-build --wait api voice-worker
```

The command in the previous section builds the API and frontend together from the current checkout.

## Live provider checks

- **LiveKit Cloud.** Set the Cloud URL and credentials and the speech provider key in staging's env file. Start the worker with `docker compose --env-file secrets/staging/staging.env -f docker-compose.staging.yml --profile voice up -d --wait`. The staging demo token explicitly dispatches to the worker name configured by `LIVEKIT_AGENT_NAME`. Use a separate Cloud project if available. When testing on a shared project, keep a unique staging worker name.
- **Google Calendar.** Set `GOOGLE_CALENDAR_DEFAULT_ID` to a dedicated test calendar. Share it with the staging service account using permission to change events and place its JSON credential in the local provider directory. Set `GOOGLE_CALENDAR_CREDENTIALS_FILE` to the corresponding path under `/run/ireceptionist/provider/` in the container. Verify the event in Google Calendar after booking, move it through the visit page, and confirm cancellation.
- **WhatsApp and SMS.** Leave staging in dry-run mode until a consenting test visitor and approved booking templates are ready. The sample tenant has no coordinator number. A successfully dispatched message still needs a provider delivery status or handset confirmation.

The [integration checklist](../../docs/LIVE_INTEGRATION_CHECKLIST.md) records the evidence needed to close each check.
