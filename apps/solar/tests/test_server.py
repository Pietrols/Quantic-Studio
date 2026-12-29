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
