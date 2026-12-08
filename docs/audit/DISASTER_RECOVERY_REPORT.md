# Disaster recovery

**Controlled PostgreSQL 16 restore passed.** A separate source database was initialized with migrations 001–010 and populated with two synthetic tenants, calls, transcripts and invoices. The migration runner upgraded that database through 013, and a second invocation applied zero migrations. PostgreSQL 16 client tools then wrote a custom archive and restored it to a distinct, initially empty database. The older attempt with PostgreSQL 18 tools failed when PostgreSQL 16 rejected `transaction_timeout`. The repeat used matching major versions.

- Restore archive size was 120,816 bytes. Restore execution measured 0.895 seconds for this fixture, with 13 required tables identified in the archive.
- Source and target each held two synthetic tenants, calls, transcripts and invoices. The invoice total was ₹2,360.00 in both databases.
- A scoped `irecep_app` transaction retrieved its one fixture call. A started test API returned HTTP 200 from `/readyz` with PostgreSQL and both tenant configurations.
- The test used a shared disposable PostgreSQL cluster, which already held the role definitions. Production cross-cluster role recreation, representative volumes, backup scheduling, retention, encryption, operator escalation, and service-level RPO/RTO remain unverified.

Reproduce with matching PostgreSQL tools, disposable source and target databases and the [backup runner](../../scripts/backup_restore_verify.py). The runner restores in one transaction and refuses a same-named target. To reproduce the fixture, set `AUDIT_SOURCE_DSN` and `AUDIT_RESTORE_DSN` to two empty, disposable databases, apply 001–010 to the source, run `AUDIT_SEED=1 PYTHONPATH=src:. uv run --locked python docs/audit/evidence/restore_lab.py`, upgrade the source with the migration runner, then run the fixture tool again without `AUDIT_SEED`. [Restore output](evidence/restore-report.json), [restored API readiness](evidence/restore-readiness.txt)
