# Outcome verification

Status **PARTIAL**. Source baseline `2ed03783d068866303d42b4cc2b074cc6e77e681`.

The engine stores evidence states and attribution keys. Provider response, delivery, and independently recorded business milestones are separate stages. The funnel sums recovery-confirming values after excluding disputed evidence. The stronger interpretation of recovery still depends on authenticity and event identity. [Outcome storage](../../src/ireceptionist/operations/storage.py#L898), [funnel](../../src/ireceptionist/operations/storage.py#L1120)

**BB-OUT-01 (P0, contained).** Baseline tenant-admin writes could submit a settlement label, amount and arbitrary provenance directly. The manual writer now refuses production requests until verified source connectors exist. Development preserves the synthetic test path. When both opportunity and workflow are present they must be related. Historic outcome evidence still requires reconciliation to source records before any reported amount is treated as economically verified. [Route](../../src/ireceptionist/api/operations_routes.py#L288), [association](../../src/ireceptionist/operations/engine.py#L374)

**BB-OUT-02 (P1, open).** The evidence write and opportunity transition are separate transactions. No staging evidence demonstrates atomic reconciliation or stable cross-provider event identity. Provider acceptance emitted by the workflow is now logged as a provider response, with production blocking simulations before they can produce acceptance. No authenticated calendar attendance, CRM completion, customer acknowledgement or settlement ingestion was verified. [Workflow evidence](../../src/ireceptionist/operations/engine.py#L338)
