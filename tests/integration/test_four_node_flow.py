import asyncio
import pytest
from networking.virtual_bus import VirtualNetworkBus, VirtualBusChannel
from networking.manager import ConnectionManager
from core.crypto import CryptoManager
from core.identity import IdentityManager
import tempfile, os


@pytest.mark.asyncio
async def test_diamond_message_delivery():
    # Start bus
    bus = VirtualNetworkBus()
    await bus.start()
    await asyncio.sleep(0.2)

    nodes = {}
    tmp_dirs = {}

    node_configs = [
        ("alice", "node_0", 0),
        ("relay1", "node_1", 1),
        ("relay2", "node_2", 2),
        ("bob",   "node_3", 3),
    ]

    for alias, node_id, idx in node_configs:
        tmpdir = tempfile.mkdtemp()
        tmp_dirs[alias] = tmpdir
        crypto = CryptoManager()
        identity = IdentityManager(data_dir=tmpdir, crypto_manager=crypto)
        identity.register(alias, "password123")
        q = asyncio.Queue()
        assembled = []

        async def on_ready(result, _assembled=assembled):
            _assembled.append(result)

        mgr = ConnectionManager(
            node_id=node_id,
            crypto_manager=crypto,
            identity_manager=identity,
            admin_queue=q,
            ui_broadcast_fn=lambda e: asyncio.sleep(0),
        )
        channel = VirtualBusChannel(node_id=node_id, node_did=identity.did)
        mgr.register_channel(channel)
        nodes[alias] = {"mgr": mgr, "identity": identity,
                        "assembled": assembled, "crypto": crypto}

    # Start all nodes
    for info in nodes.values():
        await info["mgr"].start()

    # Allow HELLO / handshake exchange
    await asyncio.sleep(1.5)

    # Alice sends to Bob
    bob_did = nodes["bob"]["identity"].did
    await nodes["alice"]["mgr"].send_sharded("Meet at noon", bob_did)

    # Wait for assembly
    deadline = asyncio.get_event_loop().time() + 5.0
    while asyncio.get_event_loop().time() < deadline:
        if nodes["bob"]["assembled"]:
            break
        await asyncio.sleep(0.1)

    assert nodes["bob"]["assembled"], "Bob should have assembled the message"
    assert nodes["bob"]["assembled"][0]["plaintext"] == "Meet at noon"

    # Relays must NOT have assembled anything
    assert not nodes["relay1"]["assembled"], "Relay1 must not see plaintext"
    assert not nodes["relay2"]["assembled"], "Relay2 must not see plaintext"

    await bus.stop()
