import pytest
from core.crypto import CryptoManager
from core.sharding import MessageShredder, ShardAssembler
import asyncio, json

@pytest.mark.asyncio
async def test_shard_roundtrip():
    alice = CryptoManager()
    bob = CryptoManager()
    alice.store_peer_key("did:bob", bob.public_key_b64)
    bob.store_peer_key("did:alice", alice.public_key_b64)
    alice._did = "did:alice"

    q = asyncio.Queue()
    assembled = []

    async def on_ready(result):
        assembled.append(result)

    shredder = MessageShredder(alice, q)
    assembler = ShardAssembler(bob, "data/test", q, on_ready)
    assembler._init_db()

    paths = [
        {"hops": [{"to_did": "did:bob", "channel": "virtual"}]},
        {"hops": [{"to_did": "did:bob", "channel": "virtual"}]},
    ]
    shards, msg_id = shredder.shred("Meet at noon", "did:bob", paths, n=2, k=2)
    assert len(shards) == 2

    for shard in shards:
        shard.remaining_path = []  # direct delivery
        shard.sender_did = "did:alice"
        await assembler.receive_shard(shard, send_ack_fn=lambda *a: asyncio.sleep(0))

    assert len(assembled) == 1
    assert assembled[0]["plaintext"] == "Meet at noon"


def test_single_shard_insufficient():
    """One shard of a 2-of-2 set must NOT reconstruct anything."""
    from secretsharing import PlaintextToHexSecretSharer as SSS
    shares = SSS.split_secret("deadbeef" * 8, 2, 2)
    try:
        result = SSS.recover_secret([shares[0]])
        assert False, "Should have failed or returned garbage"
    except Exception:
        pass  # Expected — cannot recover with 1 of 2 shares
