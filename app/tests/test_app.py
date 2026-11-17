import json
import logging

import pytest

import app as app_module


@pytest.fixture
def client():
    flask_app = app_module.create_app()
    flask_app.config.update(TESTING=True)
    return flask_app.test_client()


def test_root_renders_banner_and_version(client):
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert app_module.APP_VERSION in body
    assert app_module.read_banner() in body


def test_healthz(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.get_data(as_text=True) == "ok"


def test_version_schema(client):
    data = client.get("/version").get_json()
    assert set(data) == {"version", "banner"}
    assert data["version"] == app_module.APP_VERSION
    assert data["banner"]


def test_echo_round_trip(client):
    payload = {"hello": "world", "n": [1, 2, 3]}
    resp = client.post("/api/echo", json=payload)
    assert resp.status_code == 200
    assert resp.get_json() == {"echo": payload}


def test_echo_rejects_non_json(client):
    resp = client.post("/api/echo", data="nope", content_type="text/plain")
    assert resp.status_code == 400


def test_load_is_bounded(client):
    data = client.get("/load?ms=999999").get_json()
    assert data["burned_ms"] == app_module.LOAD_MAX_MS
    assert client.get("/load?ms=abc").status_code == 200


def test_request_log_line_is_valid_json(client, caplog):
    caplog.set_level(logging.INFO, logger="zt-app")
    client.get("/healthz", headers={"X-Request-ID": "req-123"})
    handler = logging.getLogger("zt-app").handlers[0]
    record = next(r for r in caplog.records if r.name == "zt-app")
    line = json.loads(handler.format(record))
    for field in (
        "ts",
        "level",
        "msg",
        "method",
        "path",
        "status",
        "latency_ms",
        "request_id",
        "version",
    ):
        assert field in line, field
    assert line["path"] == "/healthz"
    assert line["status"] == 200
    assert line["request_id"] == "req-123"


def test_deliberately_failing_gate_check():
    assert 1 == 2, "P6 gate: a failing test must stop the pipeline before build"
