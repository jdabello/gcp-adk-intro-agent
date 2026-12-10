from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest
from google.genai import _interactions as genai_interactions
from google.genai._gaos.types.decisions.createdecisionresponse import (
    CreateDecisionResponse,
)

import janitor.schemas as schemas
import janitor.tools as tools


# --- Date helpers -----------------------------------------------------------


def test_get_current_date_is_today_in_iso_format():
    assert tools.get_current_date() == datetime.today().strftime("%Y-%m-%d")


@pytest.mark.parametrize(
    "start, days, expected",
    [
        ("2026-01-01", 7, "2026-01-08"),
        ("2026-01-28", 7, "2026-02-04"),  # month rollover
        ("2026-12-29", 7, "2027-01-05"),  # year rollover
        ("2028-02-28", 1, "2028-02-29"),  # leap day
        ("2026-03-10", -7, "2026-03-03"),  # negative days subtract
        ("2026-03-10", 0, "2026-03-10"),
    ],
)
def test_add_days_to_date(start, days, expected):
    assert tools.add_days_to_date(start, days) == expected


def test_add_days_to_date_rejects_bad_format():
    with pytest.raises(ValueError):
        tools.add_days_to_date("03/10/2026", 7)


# --- get_compute_instance_stats ---------------------------------------------


def _series(instance_name, values):
    """Fake a Cloud Monitoring TimeSeries with the fields the tool reads."""
    return SimpleNamespace(
        metric=SimpleNamespace(labels={"instance_name": instance_name}),
        points=[SimpleNamespace(value=SimpleNamespace(double_value=v)) for v in values],
    )


def _metric_from_filter(filter_str):
    for metric in (
        "cpu/utilization",
        "network/received_bytes_count",
        "network/sent_bytes_count",
    ):
        if metric in filter_str:
            return metric
    raise AssertionError(f"unexpected filter: {filter_str}")


@patch("janitor.tools.monitoring_v3.MetricServiceClient")
def test_instance_stats_parses_ids_and_averages_points(mock_client_cls):
    fake = {
        ("vm-a", "cpu/utilization"): [0.01, 0.03],
        ("vm-a", "network/received_bytes_count"): [100.0, 300.0],
        ("vm-a", "network/sent_bytes_count"): [10.0],
        ("vm-b", "cpu/utilization"): [0.5],
    }
    requests = []

    def list_time_series(request):
        requests.append(request)
        name = request.filter.split('instance_name="')[1].split('"')[0]
        values = fake.get((name, _metric_from_filter(request.filter)))
        return [_series(name, values)] if values else []

    mock_client_cls.return_value = MagicMock(list_time_series=list_time_series)

    stats = tools.get_compute_instance_stats(
        ["proj-1/us-central1-a/vm-a", "proj-2/europe-west1-b/vm-b"]
    )

    by_name = {s["name"]: s for s in stats}
    assert by_name["vm-a"] == {
        "name": "vm-a",
        "cpu_utilization": pytest.approx(0.02),
        "received_bytes": pytest.approx(200.0),
        "sent_bytes": pytest.approx(10.0),
    }
    # Metrics with no data default to 0.
    assert by_name["vm-b"] == {
        "name": "vm-b",
        "cpu_utilization": pytest.approx(0.5),
        "received_bytes": 0,
        "sent_bytes": 0,
    }

    # Three metric queries per instance, scoped to the right project and zone.
    assert len(requests) == 6
    vm_b_requests = [r for r in requests if 'instance_name="vm-b"' in r.filter]
    assert all(r.name == "projects/proj-2" for r in vm_b_requests)
    assert all('resource.labels.zone="europe-west1-b"' in r.filter for r in vm_b_requests)


@patch("janitor.tools.monitoring_v3.MetricServiceClient")
def test_instance_stats_omits_vms_without_metrics(mock_client_cls):
    mock_client_cls.return_value = MagicMock(list_time_series=lambda request: [])
    assert tools.get_compute_instance_stats(["p/z/silent-vm"]) == []


def test_instance_stats_rejects_malformed_id():
    with patch("janitor.tools.monitoring_v3.MetricServiceClient"):
        with pytest.raises(ValueError):
            tools.get_compute_instance_stats(["missing-zone"])


# --- decide_idle_vms (Gemini Decisions API) ---------------------------------


def _vm(name, cpu=0.0, rx=0.0, tx=0.0, status="RUNNING"):
    return {
        "project_id": "p",
        "name": name,
        "zone": "us-central1-a",
        "status": status,
        "machine_type": "e2-small",
        "cpu_utilization": cpu,
        "received_bytes": rx,
        "sent_bytes": tx,
    }


def _decisions_response(idle_probs):
    """Fake an SDK Decisions reply: one noul + one score answer per VM index."""
    answers = {}
    for i, p in enumerate(idle_probs):
        answers[f"idle_{i}"] = {"type": "noul", "noul": p, "confidence": 0.9}
        answers[f"risk_{i}"] = {
            "type": "score",
            "score": 0.5,
            "legend": {"0": "Low", "1": "Medium", "2": "High"},
            "probabilities": {"0": 0.5, "1": 0.5, "2": 0.0},
            "confidence": 0.5,
        }
    return CreateDecisionResponse.model_validate({"answers": answers})


@pytest.fixture
def api_key(monkeypatch):
    monkeypatch.setattr(tools.settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(tools.settings, "IDLE_PROBABILITY_THRESHOLD", 0.7)


@pytest.fixture
def mock_create(api_key):
    """Patch the cached SDK client so no request leaves the test."""
    client = MagicMock()
    with patch("janitor.tools._decisions_client", return_value=client):
        yield client.decisions.create


def test_decide_idle_vms_keeps_only_vms_above_threshold(mock_create):
    mock_create.return_value = _decisions_response([0.97, 0.04])

    result = tools.decide_idle_vms([_vm("idle-vm"), _vm("busy-vm", cpu=0.6, rx=1e6, tx=1e6)])

    assert result == [
        {**_vm("idle-vm"), "idle_probability": 0.97, "idle_confidence": 0.9, "cleanup_risk": 0.5}
    ]
    # Output must still validate against the monitor's output schema.
    schemas.VMStatsList(vm_stats=result)


def test_decide_idle_vms_sends_batched_request(mock_create, monkeypatch):
    monkeypatch.setattr(tools.settings, "METRICS_LOOKBACK_SECONDS", 604800)
    mock_create.return_value = _decisions_response([0.9, 0.9])

    tools.decide_idle_vms([_vm("vm-a"), _vm("vm-b")])

    mock_create.assert_called_once()
    kwargs = mock_create.call_args.kwargs
    assert kwargs["model"] == "gemini-decision-1"
    assert kwargs["api_version"] == "v1beta"
    assert set(kwargs["questions"]) == {"idle_0", "risk_0", "idle_1", "risk_1"}
    assert kwargs["questions"]["idle_0"]["type"] == "noul"
    assert kwargs["questions"]["risk_1"]["criteria"] == ["Low", "Medium", "High"]
    assert "604800 seconds" in kwargs["input"]
    assert "name=vm-b" in kwargs["input"]


def test_decide_idle_vms_splits_large_inventories(mock_create):
    mock_create.side_effect = lambda **kw: _decisions_response(
        [0.9] * (len(kw["questions"]) // 2)
    )

    result = tools.decide_idle_vms([_vm(f"vm-{i}") for i in range(501)])

    assert mock_create.call_count == 2  # 500 VMs (1,000 questions) max per request
    assert len(result) == 501
    assert result[-1]["name"] == "vm-500"


def test_decide_idle_vms_raises_on_api_error(mock_create):
    request = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/decisions")
    mock_create.side_effect = genai_interactions.PermissionDeniedError(
        "Error code: 403 - API key not valid",
        response=httpx.Response(403, request=request),
        body=None,
    )
    with pytest.raises(RuntimeError, match="Gemini Decisions API error: .*403"):
        tools.decide_idle_vms([_vm("vm-a")])


def test_decide_idle_vms_requires_api_key(monkeypatch):
    monkeypatch.setattr(tools.settings, "GEMINI_API_KEY", None)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        tools.decide_idle_vms([_vm("vm-a")])


def test_decisions_client_uses_ai_studio_even_with_vertex_env(monkeypatch, api_key):
    # The agents run on Vertex, but Decisions is AI Studio only.
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "p")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")
    tools._decisions_client.cache_clear()
    try:
        api_client = tools._decisions_client()._api_client
        assert api_client.vertexai is False
        assert "generativelanguage.googleapis.com" in api_client._http_options.base_url
    finally:
        tools._decisions_client.cache_clear()
