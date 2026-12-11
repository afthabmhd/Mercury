"""Four real nodes on a real bus, over real sockets."""

import asyncio
import json

import pytest
import websockets

from core.crypto import CryptoManager
from core.identity import IdentityManager
from networking.manager import ConnectionManager
from networking.virtual_bus import ChaosConfig, VirtualBusChannel, VirtualNetworkBus

NAMES = ["alice", "relay1", "relay2", "bob"]
FINAL = ("delivered", "failed", "queued")


async def until(condition, timeout=10.0):
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.02)


class Mesh:
    def __init__(self, tmp_path):
        self.tmp_path = tmp_path

    async def __aenter__(self):
        self.bus = VirtualNetworkBus(port=0)
        await self.bus.start()
        self.wire = []  # every packet each relay was handed
        for i, name in enumerate(NAMES):
            setattr(self, name, self.node(i, name))
        await until(lambda: all(len(getattr(self, n).peers) == 3 for n in NAMES))
        return self

    def node(self, i, name):
        is_relay = "relay" in name
        identity = IdentityManager(str(self.tmp_path / name), name)
        if not is_relay:
            identity.activate(identity.create_user(name, "password123"), name)

        async def notify(_):
            pass

        manager = ConnectionManager(
            f"node_{i}", name, "relay" if is_relay else "user", identity,
            VirtualBusChannel(f"node_{i}", port=self.bus.port), notify,
            ack_timeout=0.25, jitter_ms=5)
        if is_relay:
            original = manager._relay

            async def spy(packet):
                self.wire.append((name, packet))
                await original(packet)
            manager._relay = spy
        manager.start()
        return manager

    async def __aexit__(self, *_):
        for name in NAMES:
            await getattr(self, name).close()
        await self.bus.stop()

    async def chaos(self, node, **config):
        await self.bus.set_chaos(node, ChaosConfig(**config))

    def status(self, msg_id):
        return self.alice.identity.get_message(msg_id)["status"]

    async def send(self, text):
        """Alice to Bob. Returns the message once it reaches a final status."""
        msg_id = (await self.alice.send_message(text, self.bob.identity.did))["msg_id"]
        await until(lambda: self.status(msg_id) in FINAL)
        return self.alice.identity.get_message(msg_id)

    def inbox(self):
        return [m["text"] for m in self.bob.identity.history(self.alice.identity.did)]


async def test_message_arrives_split_across_both_relays(tmp_path):
    async with Mesh(tmp_path) as mesh:
        message = await mesh.send("Meet at noon")
        assert message["status"] == "delivered" and not message["degraded"]
        assert mesh.inbox() == ["Meet at noon"]
        carried = {relay: {p["shard_index"] for r, p in mesh.wire if r == relay and p["type"] == "shard"}
                   for relay in ("relay1", "relay2")}
        assert sorted(map(sorted, carried.values())) == [[0], [1]]
        assert "Meet at noon" not in json.dumps(mesh.wire)


async def test_reply(tmp_path):
    async with Mesh(tmp_path) as mesh:
        await mesh.send("ping")
        await mesh.bob.send_message("pong", mesh.alice.identity.did)
        chat = lambda: [m["text"] for m in mesh.alice.identity.history(mesh.bob.identity.did)]
        await until(lambda: chat() == ["ping", "pong"])


async def test_reroutes_when_one_relay_silently_drops_everything(tmp_path):
    async with Mesh(tmp_path) as mesh:
        await mesh.chaos("node_1", drop_rate=1.0)
        message = await mesh.send("still here")
        assert message["status"] == "delivered"
        assert message["degraded"]  # both shares had to use relay 2
        assert mesh.inbox() == ["still here"]


async def test_survives_heavy_loss_without_duplicates(tmp_path):
    async with Mesh(tmp_path) as mesh:
        for node in ("node_1", "node_2"):
            await mesh.chaos(node, drop_rate=0.3)
        for i in range(8):
            msg_id = (await mesh.send(str(i)))["msg_id"]
            while mesh.status(msg_id) != "delivered":
                await mesh.alice.retry(msg_id)
                await asyncio.sleep(0.1)
        assert mesh.inbox() == [str(i) for i in range(8)]


async def test_reports_failure_then_retry_works(tmp_path):
    async with Mesh(tmp_path) as mesh:
        for node in ("node_1", "node_2"):
            await mesh.chaos(node, drop_rate=1.0)
        message = await mesh.send("hello?")
        assert message["status"] == "failed"
        for node in ("node_1", "node_2"):
            await mesh.chaos(node)
        await mesh.alice.retry(message["msg_id"])
        await until(lambda: mesh.inbox() == ["hello?"])


async def test_queues_while_unreachable_and_sends_on_return(tmp_path):
    async with Mesh(tmp_path) as mesh:
        await mesh.chaos("node_3", disconnected=True)
        await until(lambda: not mesh.alice.router.paths(
            mesh.alice.identity.did, mesh.bob.identity.did))
        assert (await mesh.send("for later"))["status"] == "queued"
        await mesh.chaos("node_3")
        await until(lambda: mesh.inbox() == ["for later"])


async def test_signed_out_user_gets_messages_after_signing_in(tmp_path):
    async with Mesh(tmp_path) as mesh:
        bob, bob_did = mesh.bob, mesh.bob.identity.did
        bob.identity.sign_out()
        await bob.identity_changed()
        await until(lambda: bob_did not in mesh.alice.peers)
        sent = await mesh.alice.send_message("welcome back", bob_did)
        await until(lambda: mesh.status(sent["msg_id"]) == "queued")
        bob.identity.activate(*bob.identity.unlock_user("bob", "password123"))
        await bob.identity_changed()
        await until(lambda: mesh.inbox() == ["welcome back"])


async def test_latency_slows_one_relay_not_the_whole_bus(tmp_path):
    async with Mesh(tmp_path) as mesh:
        mesh.alice._ack_timeout = 3.0
        await mesh.chaos("node_1", extra_latency_ms=400)
        start = asyncio.get_running_loop().time()
        await asyncio.gather(*(mesh.send(str(i)) for i in range(5)))
        elapsed = asyncio.get_running_loop().time() - start
        assert 0.4 <= elapsed < 1.8  # one at a time would take at least 2 seconds
        assert sorted(mesh.inbox()) == list("01234")


async def test_altered_shares_and_forged_acks_are_ignored(tmp_path):
    async with Mesh(tmp_path) as mesh:
        def make_tamper(relay):
            async def tamper(packet):
                if packet["type"] == "shard":
                    body = packet["data"]
                    packet = {**packet, "data": ("B" if body[0] == "A" else "A") + body[1:]}
                    forged = CryptoManager().sign({
                        "type": "ack", "msg_id": packet["msg_id"],
                        "shard_index": packet["shard_index"], "assembled": True,
                        "sender_did": packet["recipient_did"], "recipient_did": packet["sender_did"]})
                    await relay.channel.send({**forged, "remaining_path": [packet["sender_did"]]})
                await relay.channel.send(packet)
            return tamper
        for relay in (mesh.relay1, mesh.relay2):
            relay._relay = make_tamper(relay)
        assert (await mesh.send("intact?"))["status"] == "failed"
        assert mesh.inbox() == []


async def test_bus_refuses_an_impostor(tmp_path):
    async with Mesh(tmp_path) as mesh:
        await mesh.bob.close()
        await until(lambda: len(mesh.alice.peers) == 2)
        claim = {"type": "register", "node_id": "node_3", "label": "x", "role": "user",
                 "did": mesh.bob.identity.did, "alias": "bob", "signed_in": True, "ts": 0}
        async with websockets.connect(f"ws://127.0.0.1:{mesh.bus.port}") as ws:
            await ws.send(json.dumps(CryptoManager().sign(claim)))
            with pytest.raises(websockets.ConnectionClosed):
                await ws.recv()


async def test_nodes_reconnect_after_the_bus_restarts(tmp_path):
    async with Mesh(tmp_path) as mesh:
        port = mesh.bus.port
        await mesh.bus.stop()
        await until(lambda: not mesh.alice.peers)
        mesh.bus = VirtualNetworkBus(port=port)
        await mesh.bus.start()
        await until(lambda: all(len(getattr(mesh, n).peers) == 3 for n in NAMES))
        assert (await mesh.send("back online"))["status"] == "delivered"
