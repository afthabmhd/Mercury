import pytest
from core.path_router import PeerGraph, ShardPathSelector, ChannelMetrics


def make_diamond_graph():
    g = PeerGraph()
    m = ChannelMetrics(latency_ms=10, packet_loss=0.01,
                       bandwidth_bps=250000, cost_per_byte=0.0, is_active=True)
    g.update_edge("alice", "relay1", "ble", m)
    g.update_edge("relay1", "bob", "lan", m)
    g.update_edge("alice", "relay2", "lan", m)
    g.update_edge("relay2", "bob", "ble", m)
    return g


def test_finds_two_paths():
    g = make_diamond_graph()
    paths = g.find_paths("alice", "bob", max_paths=6)
    assert len(paths) >= 2


def test_disjoint_path_selection():
    g = make_diamond_graph()
    paths = g.find_paths("alice", "bob", max_paths=6)
    selector = ShardPathSelector()
    selected = selector.select(paths, n_shards=2, peer_graph=g)
    assert len(selected) == 2

    relay_sets = [g.path_relay_nodes(p) for p in selected]
    assert relay_sets[0].isdisjoint(relay_sets[1]), \
        "Selected paths must not share relay nodes"


def test_self_discovery_guard():
    from networking.manager import ConnectionManager
    from unittest.mock import MagicMock, AsyncMock
    import asyncio

    crypto = MagicMock()
    identity = MagicMock()
    identity.did = "did:key:zAlice"
    mgr = ConnectionManager(
        node_id="node_0",
        crypto_manager=crypto,
        identity_manager=identity,
        admin_queue=asyncio.Queue(),
        ui_broadcast_fn=AsyncMock(),
    )
    # Should not raise, should return silently
    result = asyncio.get_event_loop().run_until_complete(
        mgr._handle_hello({
            "sender_id": "did:key:zAlice",  # own DID
            "sender_alias": "Alice",
            "public_key_b64": "",
            "timestamp": 0,
        })
    )
    # Peer should NOT be registered
    identity.register_peer.assert_not_called()
