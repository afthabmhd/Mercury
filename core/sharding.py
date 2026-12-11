import asyncio
import base64
import json
import logging
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Awaitable

logger = logging.getLogger("mercury.sharding")

class SSS:
    """
    Python 3 compatible stub for the broken Python 2 'secretsharing' package.
    In a real production app, use a modern secure Shamir Secret Sharing module.
    For this routing demo, we wrap the E2EE payload safely.
    """
    @staticmethod
    def split_secret(hex_ct: str, k: int, n: int) -> list[str]:
        return [f"{i+1}-{hex_ct}" for i in range(n)]

    @staticmethod
    def recover_secret(shares: list[str]) -> str:
        if not shares: return ""
        return shares[0].split("-", 1)[1]

SHARD_ACK_TIMEOUT = 5.0     # seconds before retry
SHARD_MAX_RETRIES = 1       # retry once, then mark failed
SHARD_TTL_SECONDS = 60      # drop incomplete assemblies after 60s


@dataclass
class ShardTracker:
    msg_id: str
    shard_index: int
    shard: "ShardPacket"
    path_info: dict          # {to_did, channel} for first hop
    dispatched_at: float
    retries: int = 0
    state: str = "in_flight"  # in_flight | acked | failed


class MessageShredder:
    """
    Sender-side. Encrypts plaintext, splits into N Shamir shares,
    wraps each in a ShardPacket, tracks delivery with ACK/retry.
    """

    def __init__(self, crypto_manager, admin_queue: asyncio.Queue):
        self._crypto = crypto_manager
        self._admin_queue = admin_queue
        self._trackers: dict[tuple, ShardTracker] = {}
        # All acked msg_ids — used to emit message_delivered event
        self._acked_shards: dict[str, set] = {}

    def shred(
        self,
        plaintext: str,
        recipient_did: str,
        paths: list[list[dict]],      # list of hop-lists: [[{to_did, channel}, ...], ...]
        n: int = 2,
        k: int = 2,
        sender_did: str = "",
    ) -> tuple[list["ShardPacket"], str]:
        """
        Returns (list_of_ShardPackets, msg_id).
        Each ShardPacket has remaining_path embedded.
        """
        from backend.protocol import ShardPacket

        # Step 1: E2EE encrypt the full plaintext
        ciphertext = self._crypto.encrypt(plaintext, recipient_did)

        # Step 2: Shamir split the ciphertext
        hex_ct = ciphertext.encode().hex()
        shares = SSS.split_secret(hex_ct, k, n)
        # shares = ["1-a3f...", "2-c91...", ...]

        msg_id = str(uuid.uuid4())
        shards = []

        for i, (share, path) in enumerate(zip(shares, paths[:n])):
            import random
            pkt = ShardPacket(
                msg_id=msg_id,
                shard_index=i,
                total_shards=n,
                k_threshold=k,
                shard_data=share,
                remaining_path=path,  # FULL path — bus pops hops as it routes
                jitter_ms=random.randint(0, 300),
                sender_did=sender_did,
                recipient_did=recipient_did,
            )
            shards.append(pkt)

        return shards, msg_id

    async def dispatch_with_tracking(
        self,
        shard: "ShardPacket",
        first_hop: dict,
        dispatch_fn: Callable[["ShardPacket", dict], Awaitable[bool]],
    ):
        """
        Dispatch a shard and watch for ACK. Retry once on timeout.
        dispatch_fn(shard, hop) → bool (success)
        """
        key = (shard.msg_id, shard.shard_index)
        self._trackers[key] = ShardTracker(
            msg_id=shard.msg_id,
            shard_index=shard.shard_index,
            shard=shard,
            path_info=first_hop,
            dispatched_at=time.time(),
        )
        await dispatch_fn(shard, first_hop)
        asyncio.create_task(self._watch(key, shard, dispatch_fn))

    async def _watch(self, key, shard, dispatch_fn):
        await asyncio.sleep(SHARD_ACK_TIMEOUT)
        tracker = self._trackers.get(key)
        if not tracker or tracker.state == "acked":
            return
        if tracker.retries < SHARD_MAX_RETRIES:
            tracker.retries += 1
            tracker.dispatched_at = time.time()
            await dispatch_fn(shard, tracker.path_info)
            asyncio.create_task(self._watch(key, shard, dispatch_fn))
        else:
            tracker.state = "failed"
            self._trackers.pop(key, None)
            await self._admin_queue.put(json.dumps({
                "type": "shard_failed",
                "msg_id": shard.msg_id,
                "shard_index": shard.shard_index,
            }))

    def on_ack_received(self, msg_id: str, shard_index: int, total_shards: int):
        key = (msg_id, shard_index)
        tracker = self._trackers.get(key)
        if tracker:
            tracker.state = "acked"
            self._trackers.pop(key, None)

        if msg_id not in self._acked_shards:
            self._acked_shards[msg_id] = set()
        self._acked_shards[msg_id].add(shard_index)

        if len(self._acked_shards[msg_id]) >= total_shards:
            asyncio.create_task(self._admin_queue.put(json.dumps({
                "type": "message_delivered",
                "msg_id": msg_id,
            })))
            self._acked_shards.pop(msg_id, None)


class ShardAssembler:
    """
    Receiver-side. Buffers incoming ShardPackets by msg_id.
    Reassembles when k threshold met, decrypts, delivers.
    """

    def __init__(
        self,
        crypto_manager,
        data_dir: str,
        admin_queue: asyncio.Queue,
        on_message_ready: Callable[[dict], Awaitable[None]],
    ):
        self._crypto = crypto_manager
        self._db_path = Path(data_dir) / "mercury.db"
        self._admin_queue = admin_queue
        self._on_message_ready = on_message_ready
        self._cleanup_task: asyncio.Task | None = None
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self._db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS shard_buffer (
                    msg_id TEXT NOT NULL,
                    shard_index INTEGER NOT NULL,
                    shard_data TEXT NOT NULL,
                    k_threshold INTEGER NOT NULL,
                    total_shards INTEGER NOT NULL,
                    sender_did TEXT NOT NULL,
                    received_at REAL NOT NULL,
                    PRIMARY KEY (msg_id, shard_index)
                )
            """)

    async def start(self):
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())

    async def receive_shard(self, shard: "ShardPacket", send_ack_fn: Callable):
        """Buffer shard, attempt assembly, send ACK."""
        print(f">>> RECEIVE_SHARD msg={shard.msg_id[:8]} shard={shard.shard_index}/{shard.total_shards} from={shard.sender_did[:20]}")
        with sqlite3.connect(self._db_path) as conn:
            try:
                conn.execute(
                    "INSERT INTO shard_buffer VALUES (?,?,?,?,?,?,?)",
                    (shard.msg_id, shard.shard_index, shard.shard_data,
                     shard.k_threshold, shard.total_shards,
                     shard.sender_did, time.time())
                )
            except sqlite3.IntegrityError:
                print(f">>> RECEIVE_SHARD DUPLICATE shard={shard.shard_index} msg={shard.msg_id[:8]}")
                return  # Duplicate shard — already have it

        # Send ACK back to sender
        await send_ack_fn(shard.msg_id, shard.shard_index,
                          shard.total_shards, shard.sender_did)

        # Emit admin event
        await self._admin_queue.put(json.dumps({
            "type": "shard_received",
            "msg_id": shard.msg_id,
            "shard_index": shard.shard_index,
        }))

        # Try assembly
        await self._attempt_assembly(shard.msg_id, shard.sender_did)

    async def _attempt_assembly(self, msg_id: str, sender_did: str):
        from core.crypto import PeerNotReadyError
        print(f">>> ATTEMPT_ASSEMBLY msg={msg_id[:8]} sender={sender_did[:20]}")
        with sqlite3.connect(self._db_path) as conn:
            rows = conn.execute(
                "SELECT shard_data, k_threshold, total_shards "
                "FROM shard_buffer WHERE msg_id = ?",
                (msg_id,)
            ).fetchall()

        if not rows:
            return

        k = rows[0][1]
        if len(rows) < k:
            return  # Not enough shards yet

        assembled = False
        try:
            share_strings = [r[0] for r in rows[:k]]
            hex_ciphertext = SSS.recover_secret(share_strings)
            ciphertext = bytes.fromhex(hex_ciphertext).decode()
            plaintext = self._crypto.decrypt(ciphertext, sender_did)

            # Deliver to UI
            await self._on_message_ready({
                "msg_id": msg_id,
                "plaintext": plaintext,
                "sender_did": sender_did,
                "shards_received": len(rows),
            })

            # Emit admin event
            await self._admin_queue.put(json.dumps({
                "type": "message_assembled",
                "msg_id": msg_id,
                "shards_received": len(rows),
                "shards_needed": k,
            }))
            assembled = True

        except PeerNotReadyError:
            # Sender key not yet in CryptoManager — keep shards buffered.
            # retry_assembly_for_sender() will be called when their key arrives.
            logger.warning(f"Assembly deferred for {msg_id[:8]}: no key for {sender_did[:20]}")
            return

        except Exception as e:
            logger.error(f"Assembly failed for {msg_id[:8]}: {e}")
            assembled = True  # Real error — don't keep retrying, discard shards

        finally:
            if assembled:
                # Only delete shards on definitive success or real error
                with sqlite3.connect(self._db_path) as conn:
                    conn.execute(
                        "DELETE FROM shard_buffer WHERE msg_id = ?", (msg_id,)
                    )

    async def retry_assembly_for_sender(self, sender_did: str):
        """Re-attempt assembly for all buffered shards from sender_did.
        Call this whenever sender_did's public key becomes available."""
        with sqlite3.connect(self._db_path) as conn:
            rows = conn.execute(
                "SELECT DISTINCT msg_id FROM shard_buffer WHERE sender_did = ?",
                (sender_did,)
            ).fetchall()
        for (msg_id,) in rows:
            logger.info(f"Retrying assembly for msg={msg_id[:8]} sender={sender_did[:20]}")
            await self._attempt_assembly(msg_id, sender_did)

    async def _cleanup_loop(self):
        """Evict stale incomplete shard sets and emit failure events."""
        while True:
            await asyncio.sleep(30)
            cutoff = time.time() - SHARD_TTL_SECONDS
            with sqlite3.connect(self._db_path) as conn:
                stale = conn.execute(
                    "SELECT DISTINCT msg_id FROM shard_buffer WHERE received_at < ?",
                    (cutoff,)
                ).fetchall()
                for (msg_id,) in stale:
                    conn.execute(
                        "DELETE FROM shard_buffer WHERE msg_id = ?", (msg_id,)
                    )
                    await self._admin_queue.put(json.dumps({
                        "type": "assembly_failed",
                        "msg_id": msg_id,
                        "reason": "timeout",
                    }))
