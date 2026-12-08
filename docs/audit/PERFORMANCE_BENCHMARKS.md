# Performance benchmarks

Controlled run using the repository benchmark, in-process ASGI transport, and loopback PostgreSQL 16. The API mix includes liveness, public configuration and empty-tenant BI. The PostgreSQL workload is a pooled `SELECT 1`.

| Workload | Concurrency | Samples | Errors | p95 ms |
| --- | ---: | ---: | ---: | ---: |
| ASGI | 1 | 30 | 0 | 9.89 |
| ASGI | 10 | 100 | 0 | 159.15 |
| ASGI | 30 | 150 | 0 | 300.19 |
| PostgreSQL | 1 | 20 | 0 | 1.04 |
| PostgreSQL | 8 | 60 | 0 | 5.15 |
| PostgreSQL | 20 | 80 | 0 | 15.51 |

[Raw benchmark result](evidence/benchmark-report.json). These measurements came from the earlier candidate snapshot during the audit. They provide no PSTN latency, provider saturation, sustained workload, CPU, memory, or production capacity estimate. The proposed 98% successful-call and 2.5-second p95 response targets remain unmeasured.
