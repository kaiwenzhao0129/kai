"""The Windows safety probe gets its measured counter budget, not every probe."""

from types import SimpleNamespace

from kai.backend import fleet


def test_fleet_windows_workload_budget_is_scoped(monkeypatch):
    calls = []

    def fake_http(url, timeout=1.5):
        calls.append((url, timeout))
        if url == "http://pc/status":
            return {"busy": True, "gpu_utilization_percent": None}
        return None

    monkeypatch.setattr(fleet, "_http_json", fake_http)
    monkeypatch.setattr(fleet, "_gpu_utilization", lambda: None)
    config = SimpleNamespace(
        vision=SimpleNamespace(base_url="http://pc:11434", fallback_base_url=""),
        brain=SimpleNamespace(base_url=""),
        camera=SimpleNamespace(workload_url="http://pc/status"),
        backend=SimpleNamespace(
            gaming_pc_direct_host="pc", gaming_pc_tailscale_host=""
        ),
    )
    camera = SimpleNamespace(metrics_snapshot=lambda: {})
    result = fleet.FleetMonitor(config, camera).snapshot()
    assert calls == [("http://pc/status", 4.5), ("http://pc:11434/api/tags", 1.5)]
    assert result["gaming_pc"]["online"] is True
    # A legacy response with no sample timestamp is reachable but cannot be
    # trusted as a fresh workload or GPU-sharing signal.
    assert result["gaming_pc"]["workload_busy"] is None
    assert result["gaming_pc"]["workload_state"] == "unknown"
    assert result["gaming_pc"]["gpu_eligible"] is False
    assert result["gaming_pc"]["gpu_utilization_percent"] is None
