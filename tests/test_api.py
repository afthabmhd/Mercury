import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.config import NodeConfig
from backend.main import create_app
from core.crypto import CryptoManager

USER = {"alias": "Alice", "password": "password123"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MERCURY_CLUSTER_SECRET", "test")
    config = NodeConfig("node_0", "Alice", "user", str(tmp_path), dashboard=True,
                        bus_port=1, bus_api_port=1)  # nothing listens there
    with TestClient(create_app(config), base_url="http://localhost") as c:
        yield c


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_account_lifecycle_on_a_fresh_node(client):
    created = client.post("/register", json=USER)
    assert created.status_code == 201
    token, did = created.json()["token"], created.json()["did"]
    assert client.get("/me", headers=auth(token)).json() == {"did": did, "alias": "Alice"}
    assert client.get("/me/qr", headers=auth(token)).content.startswith(b"\x89PNG")
    assert client.post("/register", json=USER).status_code == 409

    assert client.post("/logout", headers=auth(token)).status_code == 204
    assert client.get("/me", headers=auth(token)).status_code == 401
    assert client.post("/login", json={**USER, "password": "wrong-password"}).status_code == 401
    assert client.post("/login", json=USER).json()["did"] == did


@pytest.mark.parametrize("body", [
    {"alias": "", "password": "password123"}, {"alias": "Al", "password": "short"},
    {"alias": " Al", "password": "password123"}, {"alias": "A" * 33, "password": "password123"}])
def test_weak_or_odd_credentials_are_refused(client, body):
    assert client.post("/register", json=body).status_code == 422


def test_tokens_only_work_for_their_purpose(client):
    user = client.post("/register", json=USER).json()["token"]
    operator = client.post("/admin/session").json()["token"]
    for bad in ("", "system_aggregator", user):
        assert client.get("/admin/graph", headers=auth(bad)).status_code in (401, 403)
        assert client.get("/admin/stream", params={"token": bad}).status_code in (401, 403)
    assert client.get("/me", headers=auth(operator)).status_code == 403
    assert client.get("/admin/graph", headers=auth(operator)).status_code == 503  # no bus here
    bad_chaos = client.put("/admin/chaos/node_1", headers=auth(operator), json={"drop_rate": 2})
    assert bad_chaos.status_code == 422


def test_only_local_pages_can_use_the_api(client):
    assert client.get("/status", headers={"Host": "evil.example"}).status_code == 400
    reply = client.get("/status", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in reply.headers
    token = client.post("/register", json=USER).json()["token"]
    with client.websocket_connect(f"ws://localhost/ws?token={token}",
                                  headers={"Origin": "https://evil.example"}) as ws:
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_websocket_contacts_history_and_errors(client):
    token = client.post("/register", json=USER).json()["token"]
    friend = CryptoManager().did
    with client.websocket_connect(f"ws://localhost/ws?token={token}") as ws:
        assert ws.receive_json()["type"] == "peers"

        def ask(**command):
            ws.send_json(command)
            return ws.receive_json()

        assert ask(cmd="add_contact", did="nonsense")["type"] == "error"
        assert ask(cmd="what")["type"] == "error"
        assert ask(nothing=1)["type"] == "error"
        assert ask(cmd="add_contact", did=friend, alias="Bob") == {
            "type": "contact_added", "did": friend}
        assert ws.receive_json()["peers"][0]["alias"] == "Bob"
        assert ask(cmd="send_message", to=friend, text="   ")["type"] == "error"
        assert ask(cmd="send_message", to=friend, text="x" * 4001)["type"] == "error"

        ws.send_json({"cmd": "send_message", "to": friend, "text": "hi"})
        events = [ws.receive_json() for _ in range(3)]
        assert [e["status"] for e in events if e["type"] == "status"] == ["queued"]
    history = client.get("/messages", params={"peer": friend}, headers=auth(token)).json()
    assert [(m["text"], m["status"], m["outgoing"]) for m in history] == [("hi", "queued", True)]
