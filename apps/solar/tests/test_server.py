import time

from fastapi.testclient import TestClient

from apps.solar.engine import simulate
from apps.solar.server import app
from apps.solar.tests.test_design import Study, demo

client = TestClient(app, base_url="http://127.0.0.1")


def test_two_runs_and_rights():
    data = demo()
    assert client.post("/preview", json=data["resource"]).json()["intervals"] == 4
    assert (
        client.post(
            "/runs", json=data, headers={"Origin": "https://example.org"}
        ).status_code
        == 403
    )
    a = "/runs/" + client.post("/runs", json=data).json()["token"]
    data["resource"]["redistribute"] = False
    b = "/runs/" + client.post("/runs", json=data).json()["token"]
    for url in (a, b):
        for _ in range(100):
            result = client.get(url).json()
            if result["status"] != "running":
                break
            time.sleep(0.02)
        assert result["status"] == "complete"
        assert len(client.get(url + "?offset=2").json()["page"]) == 2
    assert client.get(a + "/export/json").json() == simulate(
        Study.model_validate(demo())
    )
    assert client.get(a + "/export/pdf").content.startswith(b"%PDF")
    assert client.get(b + "/export/csv").status_code == 422
    assert client.get(a + "/snapshot?terminal=T&revision=r&index=2").status_code == 422
    assert (
        client.get(a + "/snapshot?terminal=T&revision=r&index=1").json()["status"]
        == "preview_only"
    )


def test_cancel_does_not_replace_a_result(monkeypatch):
    import threading

    from apps.solar import server

    ready = threading.Event()
    release = threading.Event()

    def paused(study, progress):
        ready.set()
        release.wait(timeout=5)
        progress(1, 1)
        return {}

    monkeypatch.setattr(server, "simulate", paused)
    token = client.post("/runs", json=demo()).json()["token"]
    try:
        assert ready.wait(timeout=3)
        assert client.delete("/runs/" + token).json() == "cancelled"
    finally:
        release.set()
    assert client.get("/runs/" + token + "/export/csv").status_code == 409


def test_cancelled_workers_remain_bounded(monkeypatch):
    import threading

    from apps.solar import server

    release = threading.Event()

    def paused(study, progress):
        release.wait(timeout=5)
        progress(1, 1)
        return {}

    monkeypatch.setattr(server, "simulate", paused)
    try:
        tokens = [client.post("/runs", json=demo()).json()["token"] for _ in range(2)]
        for token in tokens:
            assert client.delete("/runs/" + token).json() == "cancelled"
        assert client.post("/runs", json=demo()).status_code == 429
    finally:
        release.set()
        for _ in range(100):
            if not any(j["worker_active"] for j in server.jobs.values()):
                break
            time.sleep(0.01)


def test_layout_fill_endpoint():
    r = client.post(
        "/layout/fill",
        json={"study": demo(), "spec": {"count": 3, "gap_east_m": 1, "gap_south_m": 1}},
    )
    assert r.status_code == 200
    assert r.json()["quantities"]["placed"] == 2
