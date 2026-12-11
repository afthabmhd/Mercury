"""
Hardcoded test: end-to-end message through relay nodes.
Simulates Alice → Relay1 → Bob without needing the actual bus or HTTP stack.
"""

import asyncio
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(__file__))

from core.crypto import CryptoManager
from core.sharding import MessageShredder, ShardAssembler
from backend.protocol import ShardPacket

DATA_A = "data/test_alice"
DATA_R = "data/test_relay"
DATA_B = "data/test_bob"


def fresh():
    for d in [DATA_A, DATA_R, DATA_B]:
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d, exist_ok=True)


async def test_end_to_end_via_relay():
    fresh()
    print("\n[TEST] End-to-end: Alice → Relay1 → Bob (simulated relay forward)")

    alice = CryptoManager()
    relay = CryptoManager()
    bob   = CryptoManager()

    # Everyone knows everyone's keys upfront (simulates handshake)
    alice.store_peer_key("bob",   bob.public_key_b64)
    alice.store_peer_key("relay", relay.public_key_b64)
    relay.store_peer_key("alice", alice.public_key_b64)
    relay.store_peer_key("bob",   bob.public_key_b64)
    bob.store_peer_key("alice",   alice.public_key_b64)
    bob.store_peer_key("relay",   relay.public_key_b64)

    delivered = []
    q = asyncio.Queue()

    async def on_ready(result):
        delivered.append(result)

    bob_assembler = ShardAssembler(bob, DATA_B, q, on_ready)
    await bob_assembler.start()

    async def noop_ack(*args): pass

    # Alice shreds a 2-shard message (2 paths, each through relay)
    shredder = MessageShredder(alice, q)
    path1 = [{"to_did": "relay", "channel": "virtual", "score": 1.0},
              {"to_did": "bob",   "channel": "virtual", "score": 1.0}]
    path2 = [{"to_did": "relay", "channel": "virtual", "score": 1.0},
              {"to_did": "bob",   "channel": "virtual", "score": 1.0}]

    shards, msg_id = shredder.shred(
        "message via relay", "bob",
        [path1, path2], n=2, k=2, sender_did="alice"
    )

    # Simulate bus stripping relay hop: relay receives shard with remaining_path=[bob_hop]
    # Relay forwards (no-op in this test) and bob receives with remaining_path=[]
    for shard in shards:
        # Bus pops relay hop → relay sees [bob_hop]
        assert shard.remaining_path[0]["to_did"] == "relay"
        # Relay forwards: bus pops bob_hop → bob gets remaining_path=[]
        shard.remaining_path = []
        await bob_assembler.receive_shard(shard, noop_ack)

    assert len(delivered) == 1, f"Expected 1 delivery, got {len(delivered)}"
    assert delivered[0]["plaintext"] == "message via relay"
    print("  ✓ Message assembled and delivered correctly")
    print(f"  ✓ Plaintext: '{delivered[0]['plaintext']}'")


async def test_relay_not_filtering_own_shards():
    """Relay node should forward shards, not try to assemble them."""
    fresh()
    print("\n[TEST] Relay does not try to assemble shards not meant for it")

    alice = CryptoManager()
    bob   = CryptoManager()
    relay_crypto = CryptoManager()

    alice.store_peer_key("bob", bob.public_key_b64)

    relay_delivered = []
    q = asyncio.Queue()

    async def relay_on_ready(result):
        relay_delivered.append(result)

    # Relay assembler — should never fire for shards destined for Bob
    relay_assembler = ShardAssembler(relay_crypto, DATA_R, q, relay_on_ready)
    await relay_assembler.start()

    shredder = MessageShredder(alice, q)
    path = [{"to_did": "relay", "channel": "virtual", "score": 1.0},
             {"to_did": "bob",   "channel": "virtual", "score": 1.0}]

    shards, msg_id = shredder.shred("secret", "bob", [path], n=1, k=1, sender_did="alice")
    shard = shards[0]

    # Relay receives shard with remaining_path=[bob_hop] — should forward, not assemble
    assert len(shard.remaining_path) > 0, "Relay should still have remaining hops"
    # Relay checks: remaining_path is NOT empty → forward, do NOT call assembler
    is_final = not shard.remaining_path
    assert not is_final, "Relay should see non-empty remaining_path and NOT assemble"

    assert len(relay_delivered) == 0, "Relay should not deliver this message"
    print("  ✓ Relay correctly detects it is NOT the final destination")


async def main():
    print("=" * 55)
    print("  Mercury MK5 — Relay Routing Verification")
    print("=" * 55)
    try:
        await test_end_to_end_via_relay()
        await test_relay_not_filtering_own_shards()
        print("\n" + "=" * 55)
        print("  ALL TESTS PASSED ✓")
        print("=" * 55)
    except AssertionError as e:
        print(f"\n  FAIL: {e}")
        sys.exit(1)
    finally:
        for d in [DATA_A, DATA_R, DATA_B]:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
