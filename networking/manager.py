"""One node: sends, relays and receives messages over the bus."""

import asyncio
import logging
import random
import time
import uuid
from dataclasses import dataclass, field

from nacl.exceptions import CryptoError

from core.crypto import CryptoManager, verify, verify_key_from_did
from core.identity import IdentityManager
from core.path_router import PathRouter
from core.sharding import ShardAssembler, shred

logger = logging.getLogger("mercury.node")

MAX_TEXT = 4000


@dataclass
class Delivery:
    """A message on its way out."""
    owner: CryptoManager
    recipient_did: str
    k: int
    acked: dict[int, asyncio.Event]
    assembled: asyncio.Event = field(default_factory=asyncio.Event)
    seen_by_relay: dict[str, set[int]] = field(default_factory=dict)

    @property
    def degraded(self) -> bool:
        """True if one relay was given enough shares to rebuild the ciphertext."""
        return any(len(s) >= self.k for s in self.seen_by_relay.values())


class ConnectionManager:
    def __init__(self, node_id: str, label: str, role: str, identity: IdentityManager,
                 channel, notify_ui, k: int = 2, n: int = 2,
                 ack_timeout: float = 2.0, max_attempts: int = 5, jitter_ms: int = 60):
        self.node_id, self.label, self.role = node_id, label, role
        self.identity = identity
        self.channel = channel
        self.router = PathRouter()
        self.peers: dict[str, dict] = {}  # did -> verified registration
        self._notify_ui = notify_ui
        self._k, self._n = k, n
        self._ack_timeout, self._max_attempts, self._jitter = ack_timeout, max_attempts, jitter_ms
        self._assembler = ShardAssembler()
        self._deliveries: dict[str, Delivery] = {}
        self._tasks: set[asyncio.Task] = set()

    # -- lifecycle --------------------------------------------------------

    def start(self) -> None:
        self.channel.start(self._registration, self._on_packet, self._on_disconnect)

    async def close(self) -> None:
        await self._cancel_tasks()
        await self.channel.close()

    async def _cancel_tasks(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _registration(self) -> dict:
        return self.identity.crypto.sign({
            "type": "register", "node_id": self.node_id, "label": self.label,
            "role": self.role, "did": self.identity.did, "alias": self.identity.alias,
            "signed_in": self.identity.signed_in, "ts": time.time(),
        })

    async def identity_changed(self) -> None:
        """Announce who this node now is. Work for the old identity stops."""
        await self._cancel_tasks()
        self._deliveries.clear()
        self._assembler.clear()
        self.router.set_topology([], [])
        self.peers = {}
        await self.channel.register()

    async def _event(self, kind: str, **fields) -> None:
        await self.channel.send({"type": "event", "event": {"type": kind, **fields}})

    # -- what the UI sees -------------------------------------------------

    def peer_list(self) -> list[dict]:
        contacts = self.identity.contacts()
        conversations = self.identity.conversations()
        listed = []
        for did in {*contacts, *self.peers, *conversations} - {self.identity.did}:
            peer = self.peers.get(did)
            talk = conversations.get(did)
            listed.append({
                "did": did,
                "alias": contacts.get(did) or (peer["alias"] if peer else did[:20] + "…"),
                "role": peer["role"] if peer else None,
                "label": peer["label"] if peer else None,
                "signed_in": bool(peer and peer["signed_in"]),
                "is_contact": did in contacts,
                "online": bool(peer and peer["online"]),
                "reachable": bool(self.router.paths(self.identity.did, did, limit=1)),
                "unread": talk["unread"] if talk else 0,
                "last_message": talk["last"] if talk else None,
            })
        return sorted(listed, key=lambda p: (
            -(p["last_message"]["timestamp"] if p["last_message"] else 0), p["alias"].lower()))

    async def push_peers(self) -> None:
        await self._notify_ui({"type": "peers", "peers": self.peer_list()})

    # -- sending ----------------------------------------------------------

    async def send_message(self, text: str, recipient_did: str) -> dict:
        text = text.strip()
        if not text:
            raise ValueError("The message is empty")
        if len(text) > MAX_TEXT:
            raise ValueError(f"Messages can be up to {MAX_TEXT} characters")
        verify_key_from_did(recipient_did)
        if recipient_did == self.identity.did:
            raise ValueError("You cannot message yourself")
        message = self.identity.save_message(str(uuid.uuid4()), recipient_did, text, True, "sending")
        self._begin(message)
        return message

    async def retry(self, msg_id: str) -> None:
        message = self.identity.get_message(msg_id)
        if message and message["outgoing"] and message["status"] in ("failed", "queued"):
            self._begin(message)

    def _begin(self, message: dict) -> None:
        if message["msg_id"] in self._deliveries:
            return
        delivery = Delivery(self.identity.crypto, message["peer_did"], self._k,
                            {i: asyncio.Event() for i in range(self._n)})
        self._deliveries[message["msg_id"]] = delivery
        self._spawn(self._deliver(message, delivery))

    async def _set_status(self, msg_id: str, delivery: Delivery, status: str) -> None:
        self.identity.set_status(delivery.owner.did, msg_id, status, delivery.degraded)
        await self._notify_ui({"type": "status", "msg_id": msg_id, "status": status,
                               "peer_did": delivery.recipient_did, "degraded": delivery.degraded})

    async def _deliver(self, message: dict, delivery: Delivery) -> None:
        msg_id = message["msg_id"]
        me, to = delivery.owner.did, delivery.recipient_did
        try:
            routes = self.router.disjoint_paths(me, to, self._n)
            if not routes:
                await self._set_status(msg_id, delivery, "queued")
                return
            await self._set_status(msg_id, delivery, "sending")
            shards = shred(delivery.owner, message["text"], to, msg_id, self._k, self._n)
            await self._event("message_sent", msg_id=msg_id, total_shards=self._n, to_did=to)

            sends = [asyncio.create_task(self._ship(s, routes[i % len(routes)], delivery))
                     for i, s in enumerate(shards)]
            arrived = asyncio.create_task(delivery.assembled.wait())
            try:
                pending = set(sends)
                while pending and not arrived.done():
                    done, _ = await asyncio.wait({arrived, *pending},
                                                 return_when=asyncio.FIRST_COMPLETED)
                    pending -= done
            finally:
                for task in (*sends, arrived):
                    task.cancel()
            if delivery.assembled.is_set():
                status = "delivered"
            else:
                status = "failed" if self.router.paths(me, to, limit=1) else "queued"
            await self._event("message_" + status, msg_id=msg_id, degraded=delivery.degraded)
            await self._set_status(msg_id, delivery, status)
        finally:
            if self._deliveries.get(msg_id) is delivery:
                del self._deliveries[msg_id]

    async def _ship(self, shard: dict, route: list[str], delivery: Delivery) -> None:
        """Send one share until it is acknowledged, changing route on failure."""
        index = shard["shard_index"]
        for attempt in range(self._max_attempts):
            if attempt:
                options = self.router.paths(shard["sender_did"], shard["recipient_did"])
                if not options:
                    return
                route = options[0]
            for relay in route[:-1]:
                delivery.seen_by_relay.setdefault(relay, set()).add(index)
            await self._event("shard_sent", msg_id=shard["msg_id"], shard_index=index,
                              attempt=attempt + 1, route=route)
            await self.channel.send({**shard, "remaining_path": route})
            try:
                await asyncio.wait_for(delivery.acked[index].wait(), self._ack_timeout)
                self.router.record(route, ok=True)
                return
            except asyncio.TimeoutError:
                self.router.record(route, ok=False)

    # -- receiving --------------------------------------------------------

    async def _on_packet(self, packet: dict) -> None:
        kind = packet.get("type")
        if kind == "topology":
            await self._on_topology(packet)
        elif kind in ("shard", "ack"):
            if packet.get("remaining_path"):
                self._spawn(self._relay(packet))
            elif packet.get("recipient_did") == self.identity.did:
                await (self._on_shard if kind == "shard" else self._on_ack)(packet)

    async def _relay(self, packet: dict) -> None:
        await asyncio.sleep(random.uniform(0, self._jitter) / 1000)
        await self.channel.send(packet)

    async def _on_topology(self, frame: dict) -> None:
        # The bus is untrusted: accept a node only if it signed its own entry.
        nodes = {}
        for entry in frame["nodes"]:
            signed = {k: v for k, v in entry.items() if k != "online"}
            if verify(signed, entry.get("did")):
                nodes[entry["node_id"]] = entry
        self.peers = {e["did"]: e for e in nodes.values() if e["did"] != self.identity.did}
        self.router.set_topology(
            [e["did"] for e in nodes.values()],
            [(nodes[a]["did"], nodes[b]["did"]) for a, b in frame["links"]
             if a in nodes and b in nodes])
        await self.push_peers()
        if self.identity.signed_in:
            for message in self.identity.unsent():
                if self.router.paths(self.identity.did, message["peer_did"], limit=1):
                    self._begin(message)

    async def _on_disconnect(self) -> None:
        self.peers = {}
        self.router.set_topology([], [])
        await self.push_peers()

    async def _on_shard(self, shard: dict) -> None:
        if not self.identity.signed_in:
            return
        msg_id, sender = shard["msg_id"], shard["sender_did"]
        assembled = self.identity.has_message(msg_id)
        if not assembled:
            try:
                text = self._assembler.add(self.identity.crypto, shard)
            except (CryptoError, ValueError, TypeError) as e:
                logger.warning("%s: rejected message %s: %s", self.node_id, msg_id[:8], e)
                await self._event("message_rejected", msg_id=msg_id)
                return
            if text is not None:
                assembled = True
                message = self.identity.save_message(msg_id, sender, text, False, "received")
                await self._event("message_assembled", msg_id=msg_id)
                if message:
                    await self._notify_ui({"type": "message", "message": message})
                    await self.push_peers()
        # A repeated share is acknowledged again: the first reply may be lost.
        await self._send_ack(shard, assembled)

    async def _send_ack(self, shard: dict, assembled: bool) -> None:
        sender = shard["sender_did"]
        routes = self.router.paths(self.identity.did, sender)
        if not routes:
            return
        ack = self.identity.crypto.sign({
            "type": "ack", "msg_id": shard["msg_id"], "shard_index": shard["shard_index"],
            "assembled": assembled, "sender_did": self.identity.did, "recipient_did": sender,
        })
        await self.channel.send({**ack, "remaining_path": random.choice(routes[:2])})

    async def _on_ack(self, ack: dict) -> None:
        delivery = self._deliveries.get(ack["msg_id"])
        signed = {k: v for k, v in ack.items() if k != "remaining_path"}
        if (not delivery or ack["sender_did"] != delivery.recipient_did
                or not verify(signed, delivery.recipient_did)):
            return
        if ack["shard_index"] in delivery.acked:
            delivery.acked[ack["shard_index"]].set()
        if ack["assembled"]:
            delivery.assembled.set()
