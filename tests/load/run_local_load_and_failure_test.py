"""Async Load, Concurrency & Failure-Injection Benchmark for ShopEase.

Measures actual RPS, P50/P95/P99 latency, and error rates against a live
backend (without claiming unverified 10M concurrency), plus deterministic
in-process Redis & LLM outage failure drills.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import statistics
import sys
import time
from pathlib import Path
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(sorted_vals[int(k)], 2)
    return round(sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f), 2)


async def _run_batch(name: str, total: int, concurrency: int, worker_fn) -> dict:
    sem = asyncio.Semaphore(concurrency)
    latencies_ms: list[float] = []
    status_counts: dict[int, int] = {}
    exceptions = 0

    async def _one(idx: int) -> None:
        nonlocal exceptions
        async with sem:
            t0 = time.perf_counter()
            try:
                status = await worker_fn(idx)
                status_counts[status] = status_counts.get(status, 0) + 1
            except Exception:
                exceptions += 1
            finally:
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    wall_t0 = time.perf_counter()
    await asyncio.gather(*[_one(i) for i in range(total)])
    wall_s = max(0.001, time.perf_counter() - wall_t0)
    latencies_ms.sort()

    errors_5xx = sum(cnt for code, cnt in status_counts.items() if code >= 500) + exceptions
    return {
        "scenario": name,
        "requests": total,
        "concurrency": concurrency,
        "wall_seconds": round(wall_s, 3),
        "rps": round(total / wall_s, 2),
        "p50_ms": _percentile(latencies_ms, 50),
        "p95_ms": _percentile(latencies_ms, 95),
        "p99_ms": _percentile(latencies_ms, 99),
        "mean_ms": round(statistics.mean(latencies_ms), 2) if latencies_ms else 0.0,
        "status_counts": status_counts,
        "errors_5xx": errors_5xx,
        "error_rate_pct": round((errors_5xx / total) * 100.0, 2) if total else 0.0,
    }


async def run_live_benchmarks(base_url: str, concurrency: int, requests_per_scenario: int) -> list[dict]:
    """Execute concurrent HTTP load scenarios against a live FastAPI server."""
    results: list[dict] = []
    limits = httpx.Limits(max_connections=max(20, concurrency * 2), max_keepalive_connections=concurrency)

    async with httpx.AsyncClient(base_url=base_url, timeout=15.0, limits=limits) as client:
        # Scenario 1: Readiness probe load
        results.append(
            await _run_batch(
                "health_ready_burst",
                total=requests_per_scenario,
                concurrency=concurrency,
                worker_fn=lambda _: _get_status(client, "/health/ready"),
            )
        )

        # Create isolated synthetic load-test tenant for authenticated read load
        unique = int(time.time())
        signup_res = await client.post(
            "/api/v1/auth/signup",
            json={
                "business_name": f"LoadBench Co {unique}",
                "full_name": "Load Tester",
                "email": f"loadbench{unique}@example.com",
                "username": f"loadbench_{unique}",
                "password": "LoadBenchPass123!",
            },
        )
        auth_headers: dict[str, str] = {}
        if signup_res.status_code in (200, 201):
            token = signup_res.json().get("access_token")
            if token:
                auth_headers = {"Authorization": f"Bearer {token}"}

        # Scenario 2: Versioned API authenticated order + call list reads
        results.append(
            await _run_batch(
                "api_v1_orders_read_spike",
                total=requests_per_scenario,
                concurrency=concurrency,
                worker_fn=lambda _: _get_status(client, "/api/v1/orders", headers=auth_headers),
            )
        )

        # Scenario 3: Voice incoming burst + immediate cleanup status so active-call quota stays clean
        async def _voice_turn(idx: int) -> int:
            sid = f"CA_LOAD_{unique}_{idx}"
            resp = await client.post("/voice/incoming", data={"CallSid": sid, "From": "+919876543210"})
            await client.post(
                "/voice/status",
                data={"CallSid": sid, "CallStatus": "completed", "CallDuration": "5"},
            )
            return resp.status_code

        results.append(
            await _run_batch(
                "voice_incoming_webhook_burst",
                total=max(20, requests_per_scenario // 2),
                concurrency=min(concurrency, 20),
                worker_fn=_voice_turn,
            )
        )

        # Scenario 4: Prometheus /metrics scrape under load
        results.append(
            await _run_batch(
                "prometheus_metrics_scrape",
                total=max(20, requests_per_scenario // 3),
                concurrency=min(concurrency, 15),
                worker_fn=lambda _: _get_status(client, "/metrics"),
            )
        )

    return results


async def _get_status(client: httpx.AsyncClient, path: str, headers: dict | None = None) -> int:
    r = await client.get(path, headers=headers or {})
    return r.status_code


async def run_failure_drills() -> dict:
    """Deterministic graceful degradation drills (Redis outage + total LLM outage)."""
    from app.agents.graph import VoiceAgentOrchestrator
    from app.db.database import get_session_factory, init_db
    from app.services.llm_service import LLMResult, LLMService
    from app.services.state_store import ConversationStateStore

    await init_db()

    # Drill 1: Unreachable Redis trips circuit breaker cleanly & falls back to memory without exception
    drill_store = ConversationStateStore("redis://127.0.0.1:6399/0")
    _ = await drill_store.get_json("drill:probe")
    redis_circuit_tripped = bool(drill_store._redis_unavailable)
    await drill_store.set_json("drill:cache", {"ok": True}, ttl_seconds=30)
    cached = await drill_store.get_json("drill:cache")
    redis_drill_ok = redis_circuit_tripped and bool(cached and cached.get("ok") is True)

    # Drill 2: Primary + Secondary LLM unreachable -> clean fallback / handoff readiness
    orch = VoiceAgentOrchestrator()
    factory = get_session_factory()
    async with factory() as db:
        with patch.object(
            LLMService,
            "generate_reply",
            return_value=LLMResult(text="", provider="none:circuit_open", used_fallback=True, error="LLM outage"),
        ):
            turn = await orch.process_turn(db, "CA_DRILL_OUTAGE", "+919876543210", "Where is my order?")
    llm_drill_ok = bool(turn.reply_text and len(turn.reply_text) > 5)

    return {
        "redis_outage_graceful_fallback": redis_drill_ok,
        "llm_outage_graceful_degradation": llm_drill_ok,
        "llm_outage_reply_preview": turn.reply_text[:120],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ShopEase concurrency load & failure drills.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--concurrency", type=int, default=40)
    parser.add_argument("--requests", type=int, default=200)
    args = parser.parse_args()

    load_results = asyncio.run(run_live_benchmarks(args.base_url, args.concurrency, args.requests))
    failure_results = asyncio.run(run_failure_drills())

    report = {
        "target": args.base_url,
        "note": "Measured locally on single-node dev host; not a claim of 10M multi-region capacity.",
        "load_benchmarks": load_results,
        "failure_drills": failure_results,
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
