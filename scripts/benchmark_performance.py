"""Phase 23: Reproducible API and PostgreSQL pool concurrency benchmark."""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from ireceptionist.api.app import create_app
from ireceptionist.integrations.pg_pool import close_all_pg_pools, pg_connection
from ireceptionist.settings import AppSettings, get_settings


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int((pct / 100.0) * (len(sorted_vals) - 1))))
    return round(sorted_vals[idx], 2)


async def _bench_asgi_concurrency(concurrency: int, total_requests: int) -> dict[str, object]:
    with TemporaryDirectory(prefix="irecep_bench_") as tmp:
        cfg_dir = Path(tmp) / "clients"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        src_cfg = Path("configs/clients/darion_demo_realty.yaml")
        if src_cfg.is_file():
            cfg_dir.joinpath("darion_demo_realty.yaml").write_text(src_cfg.read_text(encoding="utf-8"), encoding="utf-8")

        settings = AppSettings(
            _env_file=None,
            app_env="test",
            auth_mode="open",
            active_client_id="darion_demo_realty",
            client_configs_dir=cfg_dir,
            database_url="",
        )
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: settings

        latencies_ms: list[float] = []
        errors = 0
        sem = asyncio.Semaphore(concurrency)

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://bench.local") as client:
            async def _one(i: int) -> None:
                nonlocal errors
                path = "/livez" if i % 3 == 0 else (
                    "/api/v1/public/clients/darion_demo_realty" if i % 3 == 1 else "/api/v1/clients/darion_demo_realty/bi"
                )
                async with sem:
                    t0 = time.perf_counter()
                    resp = await client.get(path)
                    latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                    if resp.status_code != 200:
                        errors += 1

            wall_t0 = time.perf_counter()
            await asyncio.gather(*(_one(i) for i in range(total_requests)))
            wall_s = max(0.001, time.perf_counter() - wall_t0)

        latencies_ms.sort()
        return {
            "concurrency": concurrency,
            "requests": total_requests,
            "errors": errors,
            "rps": round(total_requests / wall_s, 1),
            "p50_ms": round(statistics.median(latencies_ms), 2),
            "p95_ms": _percentile(latencies_ms, 95),
            "p99_ms": _percentile(latencies_ms, 99),
            "max_ms": round(max(latencies_ms), 2),
        }


def _bench_postgres_pool(database_url: str, concurrency: int, queries: int) -> dict[str, object]:
    latencies_ms: list[float] = []
    errors = 0

    def _run_query() -> float:
        t0 = time.perf_counter()
        with pg_connection(database_url, tenant_id="darion_demo_realty") as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
        return (time.perf_counter() - t0) * 1000.0

    wall_t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(_run_query) for _ in range(queries)]
        for fut in futures:
            try:
                latencies_ms.append(fut.result(timeout=15))
            except Exception:
                errors += 1
    wall_s = max(0.001, time.perf_counter() - wall_t0)
    latencies_ms.sort()
    return {
        "pg_concurrency": concurrency,
        "queries": queries,
        "errors": errors,
        "qps": round(queries / wall_s, 1),
        "p50_ms": round(statistics.median(latencies_ms), 2) if latencies_ms else None,
        "p95_ms": _percentile(latencies_ms, 95) if latencies_ms else None,
        "p99_ms": _percentile(latencies_ms, 99) if latencies_ms else None,
    }


def main() -> int:
    api_results = []
    for conc, total in ((1, 30), (10, 100), (30, 150)):
        api_results.append(asyncio.run(_bench_asgi_concurrency(conc, total)))

    dsn = get_settings().database_url.strip()
    pg_results = []
    if dsn.startswith(("postgresql://", "postgres://")):
        try:
            for conc, total in ((1, 20), (8, 60), (20, 80)):
                pg_results.append(_bench_postgres_pool(dsn, conc, total))
        finally:
            close_all_pg_pools()

    report = {
        "api_asgi_benchmarks": api_results,
        "postgres_pool_benchmarks": pg_results,
    }
    print(json.dumps(report, indent=2))
    has_api_errors = any(int(r["errors"]) > 0 for r in api_results)
    has_pg_errors = any(int(r["errors"]) > 0 for r in pg_results)
    return 1 if (has_api_errors or has_pg_errors) else 0


if __name__ == "__main__":
    sys.exit(main())
