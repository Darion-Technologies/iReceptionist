# Customer memory

Status **PARTIAL**. Source baseline `2ed03783d068866303d42b4cc2b074cc6e77e681`.

Call and lead storage can look up a previous record by tenant and normalized phone number and return name, interest and prior lead identifiers. This is returning-caller lookup. No verified longitudinal identity, preference proof, cross-channel resolution, merge review, or memory provenance and expiration model was established. [Storage lookup](../../src/ireceptionist/integrations/storage.py#L1451)

**BB-VOICE-01 (P0, remediated locally).** Source inspection showed an ordinary incoming call used that lookup immediately and added the resulting personal record to the model prompt before identity verification. The worker now starts with blank identity fields and a generic disclosed AI greeting. The prompt builder permits explicitly verified caller history only. Regression assertions cover both unverified and explicitly verified prompt rendering. Prior data remains accessible to authorized staff under ordinary tenant controls. [Worker](../../src/ireceptionist/agent/voice_agent.py#L198), [prompt](../../src/ireceptionist/config/loader.py#L326), [regression](../../tests/test_config_loader.py)

Customer memory remains unavailable in live conversation until an independently verified identity flow and purpose-level access checks exist. Consented correction, access, deletion and retention need controlled workflow evidence before a pilot treats recorded preferences as current facts.
