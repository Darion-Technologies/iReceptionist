# Architecture audit

```mermaid
flowchart LR
  Browser --> API[FastAPI and React]
  Carrier --> SIP[LiveKit SIP]
  SIP --> Worker[Voice worker]
  Browser --> LK[LiveKit WebRTC]
  LK --> Worker
  API --> TenantDB[(PostgreSQL tenant role)]
  API --> SystemDB[(PostgreSQL platform role)]
  Worker --> TenantDB
  Worker --> SystemDB
  Worker --> Speech[STT, LLM and TTS]
  API --> External[Calendar, messaging and payments]
  Worker --> External
```

- `api/app.py` composes the public and authenticated routes, mounts the frontend, and runs the periodic sweep. `agent/voice_agent.py` owns speech sessions, and `agent/tools.py` bridges model decisions to shared storage and provider adapters. `integrations/pg_pool.py` is a dependency hub shared by both processes.
- A browser booking reserves in PostgreSQL, then calls Calendar and persists the result. Confirmation notification follows a saved confirmation. A failure between provider acceptance and persistence still needs a durable reconciliation process.
- A call enters through SIP, resolves a DID, creates room-linked state, runs STT → LLM → TTS, and finalizes call and usage state. Carrier webhook and worker identifiers are independent. The system lacks authoritative correlation and restart recovery for that boundary.
- A payment callback authenticates the provider event and reconciles the issued invoice and subscription. External settlement, refunds and disputes remain separately unverified.
- The periodic sweep shares the API lifecycle. Due workflow claiming is durable; dispatch acknowledgement and downstream evidence are separate writes. A deployment restart can leave a claimed action ambiguous.

The modular monolith supports the present scope. Durable reconciliation across provider boundaries is the main architectural dependency for the pilot. See the [workflow](WORKFLOW_ENGINE_AUDIT.md), [telephony](TELEPHONY_AUDIT.md), and [financial](FINANCIAL_INTEGRITY_AUDIT.md) audit reports.
