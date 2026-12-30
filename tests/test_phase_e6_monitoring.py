"""Phase E6 Tests: Prometheus Metrics, Infra Telemetry API, Alert Rules, CI & Benchmark Script."""

import json
from pathlib import Path
import pytest
import yaml

from app.services.metrics_service import record_llm_metric, record_voice_failure
from tests.load.run_local_load_and_failure_test import run_failure_drills
from tests.load.seed_scale_benchmark import seed_benchmark_db

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.asyncio
async def test_e6_prometheus_metrics_and_infra_dashboard_endpoint(client, admin_headers):
    """Verify /metrics Prometheus exposition, /metrics/summary, and /api/v1/infra/metrics."""
    record_llm_metric("gemini:test-model", ok=True, tokens_used=125)
    record_voice_failure("tts_timeout")

    # Public /metrics & /metrics/summary
    m_res = await client.get("/metrics")
    assert m_res.status_code == 200
    body = m_res.text
    assert "shopease_http_requests_total" in body
    assert "shopease_http_request_duration_seconds" in body
    assert "shopease_llm_requests_total" in body
    assert "shopease_llm_tokens_total" in body
    assert "shopease_voice_failures_total" in body
    assert "shopease_active_voice_calls" in body

    s_res = await client.get("/metrics/summary")
    assert s_res.status_code == 200
    snap = s_res.json()
    assert snap["http_requests_total"] >= 1
    assert snap["llm_tokens_total"] >= 125
    assert snap["voice_failures_total"] >= 1

    # Protected /api/v1/infra/metrics requires platform:superadmin role & returns full infra snapshot
    unauth = await client.get("/api/v1/infra/metrics")
    assert unauth.status_code == 401

    # Standard merchant business owner must be denied platform infra telemetry (403)
    merchant_signup = await client.post(
        "/auth/signup",
        json={
            "business_name": "E6 Merchant RBAC Store",
            "full_name": "Merchant Owner",
            "email": "e6_merchant_owner@example.com",
            "username": "e6_merchant_owner",
            "password": "StrongPassword!123",
        },
    )
    assert merchant_signup.status_code == 201
    merchant_headers = {"Authorization": f"Bearer {merchant_signup.json()['access_token']}"}
    client.cookies.clear()
    merchant_denied = await client.get("/api/v1/infra/metrics", headers=merchant_headers)
    assert merchant_denied.status_code == 403

    infra = await client.get("/api/v1/infra/metrics", headers=admin_headers)
    assert infra.status_code == 200
    payload = infra.json()
    for section in ("runtime", "database", "redis_cache", "quotas"):
        assert section in payload

    # Platform admin sees admin flag on /api/integrations while merchant does not
    admin_int = await client.get("/api/integrations", headers=admin_headers)
    assert admin_int.status_code == 200
    assert admin_int.json()["is_platform_admin"] is True

    merchant_int = await client.get("/api/integrations", headers=merchant_headers)
    assert merchant_int.status_code == 200
    assert merchant_int.json()["is_platform_admin"] is False


@pytest.mark.asyncio
async def test_e6_monitoring_artifacts_cicd_and_scale_drills(tmp_path):
    """Verify Prometheus alerts, Grafana JSON, CI YAML, failure drills, and scale seeder."""
    prom_cfg = yaml.safe_load((ROOT / "infra/monitoring/prometheus.yml").read_text(encoding="utf-8"))
    assert "scrape_configs" in prom_cfg

    alerts = yaml.safe_load((ROOT / "infra/monitoring/alert_rules.yml").read_text(encoding="utf-8"))
    alert_names = {r["alert"] for r in alerts["groups"][0]["rules"]}
    assert {"ShopEaseHighErrorRate", "ShopEaseHighAPILatencyP95", "ShopEaseLLMProviderFailures"}.issubset(alert_names)

    grafana = json.loads((ROOT / "infra/monitoring/grafana-dashboard.json").read_text(encoding="utf-8"))
    assert grafana["title"].startswith("ShopEase")
    assert len(grafana["panels"]) >= 4

    ci = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    assert {"backend-verify", "frontend-verify", "docker-smoke"}.issubset(set(ci["jobs"].keys()))

    assert (ROOT / "docs/ENTERPRISE_ARCHITECTURE.md").exists()
    assert (ROOT / "tests/load/k6_load_suite.js").exists()

    # Run deterministic failure drills + small isolated benchmark seed test
    drills = await run_failure_drills()
    assert drills["redis_outage_graceful_fallback"] is True
    assert drills["llm_outage_graceful_degradation"] is True

    bench_db = tmp_path / "bench_unit.db"
    summary = seed_benchmark_db(bench_db, num_tenants=5, num_users=50)
    assert summary["tenants_seeded"] == 5
    assert summary["users_seeded"] == 50
    assert summary["orders_seeded"] == 50
