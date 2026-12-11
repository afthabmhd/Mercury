# networking/manager.py

import asyncio
import json
import logging
import time
from typing import Callable, Awaitable

from networking.channel import Channel
from core.path_router import PeerGraph, ShardPathSelector, ChannelMetrics
from core.fusion import FusionEngine
from core.sharding import MessageShredder, ShardAssembler

logger = logging.getLogger("mercury.manager")


class ConnectionManager:

    def __init__(
        self,
        node_id: str,
        crypto_manager,
        identity_manager,
        admin_queue: asyncio.Queue,
        ui_broadcast_fn: Callable[[dict], Awaitable[None]],
    ):
        self.node_id = node_id
        self.crypto = crypto_manager
        self.identity = identity_manager
        self.admin_queue = admin_queue
        self.ui_broadcast = ui_broadcast_fn

        self.channels: dict[str, Channel] = {}
        self.peer_graph = PeerGraph()
        self.fusion = FusionEngine()
        self.path_selector = ShardPathSelector()
        self._seen_packets: set[str] = set()
        self.assembled_messages: list[dict] = []  # for tests

        self.shredder = MessageShredder(crypto_manager, admin_queue)
        self.assembler: ShardAssembler | None = None  # set after identity known

    def register_channel(self, channel: Channel):
        self.channels[channel.name] = channel

    async def start(self):
        """Start all channels. Must be called after identity is set."""
        local_did = self.identity.did

        # ── Migrate peer_graph edges from any old DID to the real user DID ──
        # This handles the case where a relay node auto-generated a DID before
        # the real user logged in. The graph has edges indexed under the old
        # relay DID; we must move them so find_paths(local_did, ...) works.
        self._migrate_graph_to_did(local_did)

        # Set up assembler now that we have a DID (idempotent — replace if already set)
        self.assembler = ShardAssembler(
            crypto_manager=self.crypto,
            data_dir=f"data/{self.node_id}",
            admin_queue=self.admin_queue,
            on_message_ready=self._on_message_assembled,
        )
        await self.assembler.start()

        for channel in self.channels.values():
            await channel.start(local_did, self._on_receive_raw)

        # Broadcast HELLO to announce presence
        asyncio.create_task(self._broadcast_hello())

    def _migrate_graph_to_did(self, real_did: str):
        """Re-index all graph edges that belong to this node under real_did.

        At startup, relay nodes auto-generate a temporary DID before a real
        user logs in. The topology broadcast arrives and builds graph edges
        indexed under that temp DID. When the real user logs in we must move
        those edges to the real DID so find_paths(real_did, ...) works.

        The old heuristic (skip nodes with in-edges) was wrong: the diamond
        topology adds BIDIRECTIONAL edges, so every node in the graph has
        in-edges, and the migration was silently skipped every single time.
        The correct approach: if real_did is not in the graph at all, scan
        for any node that is NOT a known peer and migrate it.
        """
        graph = self.peer_graph._graph
        if real_did in graph:
            return  # Already indexed under the real DID — nothing to do

        known_peer_dids = {p.did for p in self.identity.get_all_peers()}

        for old_did in list(graph.nodes()):
            if old_did == real_did:
                continue
            # Skip nodes that are genuine remote peers — only migrate the
            # local node's own stale DID (i.e. not in the peer registry).
            if old_did in known_peer_dids:
                continue

            out_edges = list(graph.out_edges(old_did, data=True, keys=True))
            in_edges  = list(graph.in_edges(old_did, data=True, keys=True))
            if not out_edges and not in_edges:
                continue

            logger.info(
                f"Migrating peer_graph node {old_did[:20]}... → {real_did[:20]}..."
            )
            # Re-add all outbound edges under the real DID
            for _u, v, key, data in out_edges:
                graph.add_edge(real_did, v, key=key, **data)
            # Redirect inbound edges to the real DID (other nodes pointing at us)
            for u, _v, key, data in in_edges:
                graph.add_edge(u, real_did, key=key, **data)
            graph.remove_node(old_did)
            # Only one such node should exist per process
            break

    async def _broadcast_hello(self):
        while True:
            hello = {
                "type": "hello",
                "v": "1.0",
                "sender_id": self.identity.did,
                "sender_alias": self.identity.alias,
                "public_key_b64": self.crypto.public_key_b64,
                "timestamp": time.time(),
                "payload": "",
                "id": f"hello-{time.time()}",
                "ttl": 1,
                "hops": 0,
                "seen_by": [],
            }
            raw = json.dumps(hello).encode()
            for channel in self.channels.values():
                await channel.send("broadcast", raw)
            await asyncio.sleep(10)  # re-announce every 10 seconds

    async def _on_receive_raw(self, raw: bytes):
        try:
            data = json.loads(raw)
        except Exception:
            return

        # Deduplication
        packet_id = data.get("id") or data.get("msg_id", "")
        shard_key = f"{packet_id}-{data.get('shard_index', '')}"
        if shard_key in self._seen_packets:
            return
        self._seen_packets.add(shard_key)
        if len(self._seen_packets) > 10000:
            # Prune oldest 20%
            items = list(self._seen_packets)
            self._seen_packets = set(items[2000:])

        # Route by type
        pkt_type = data.get("type", "")

        if pkt_type == "hello":
            await self._handle_hello(data)

        elif pkt_type == "handshake":
            await self._handle_handshake(data)

        elif pkt_type == "shard_ack":
            self.shredder.on_ack_received(
                data["msg_id"], data["shard_index"], data["total_shards"]
            )

        elif "shard_index" in data:
            # ShardPacket
            await self._handle_shard(data)

        elif pkt_type == "text":
            await self._handle_text(data)

        elif pkt_type == "topology_update":
            await self._handle_topology_update(data)

    async def _handle_hello(self, data: dict):
        sender_did = data.get("sender_id", "")
        if sender_did == self.identity.did:
            return  # Ignore own HELLO — isolation guard

        sender_alias = data.get("sender_alias", "unknown")
        pub_key = data.get("public_key_b64", "")
        received_at = time.time()
        sent_at = data.get("timestamp", received_at)
        latency_ms = max(0.0, (received_at - sent_at) * 1000)

        # Register peer — preserve existing peer_type (never downgrade contact→relay)
        existing = next((p for p in self.identity.get_all_peers() if p.did == sender_did), None)
        peer_type = existing.peer_type if existing else "relay"
        self.identity.register_peer(sender_did, sender_alias, pub_key, peer_type)

        # Update PeerGraph
        # We assume we received this via the first channel that delivered it
        # In virtual mode, all traffic comes via the virtual channel
        for ch_name, channel in self.channels.items():
            m = channel.get_metrics()
            m.latency_ms = latency_ms
            self.peer_graph.update_edge(
                self.identity.did, sender_did, ch_name, m
            )

        # Emit admin event
        await self.admin_queue.put(json.dumps({
            "type": "peer_discovered",
            "node_id": self.node_id,
            "peer_did": sender_did,
            "peer_alias": sender_alias,
            "latency_ms": latency_ms,
        }))

        await self.ui_broadcast({"type": "peer_update",
                                  "peers": [p.dict() for p in
                                            self.identity.get_all_peers()]})

        # Retry any buffered shards from this sender now that we have their key
        if self.assembler:
            await self.assembler.retry_assembly_for_sender(sender_did)

        # Respond with our own handshake
        await self._send_handshake(sender_did)

    async def _handle_topology_update(self, data: dict):
        from core.path_router import ChannelMetrics
        m = ChannelMetrics(latency_ms=10.0, bandwidth_bps=100_000, packet_loss=0.0)

        dids = data.get("dids", {})
        edges = data.get("edges", [])
        pub_keys = data.get("pub_keys", {})

        # Prune graph nodes whose DIDs are no longer on the bus.
        # Do NOT clear() the whole graph — that would wipe HELLO-derived edges
        # for peers that aren't in the topology snapshot at this exact moment.
        live_dids = set(dids.keys()) | {self.identity.did}
        for stale in [n for n in list(self.peer_graph._graph.nodes())
                      if n not in live_dids]:
            self.peer_graph._graph.remove_node(stale)
            logger.debug(f"Pruned stale graph node {stale[:20]}...")

        # Add pre-configured identities with their public keys
        # Preserve existing peer_type — never downgrade a contact to a relay
        for did, node_id in dids.items():
            if did != self.identity.did:
                alias_map = {"node_0": "Alice", "node_1": "Relay 1", "node_2": "Relay 2", "node_3": "Bob"}
                alias = alias_map.get(node_id, node_id)
                pub_key = pub_keys.get(did, "")
                existing = next((p for p in self.identity.get_all_peers() if p.did == did), None)
                peer_type = existing.peer_type if existing else "relay"
                self.identity.register_peer(did, alias, pub_key, peer_type)

        # Add graph edges in BOTH directions — the diamond topology is
        # conceptually undirected, but the bus emits directed edges.
        # Without reverse edges, nodes that only appear as edge targets
        # (e.g., Alice from Bob's perspective) have no outbound path.
        local_did = self.identity.did
        for edge in edges:
            self.peer_graph.update_edge(edge["from"], edge["to"], "virtual", m)
            self.peer_graph.update_edge(edge["to"], edge["from"], "virtual", m)

        # After topology update, migrate graph to the real user DID in case
        # the user logged in after the initial topology packet arrived.
        self._migrate_graph_to_did(local_did)

        # Notify UI so sidebar updates with all peers
        await self.ui_broadcast({"type": "peer_update",
                                  "peers": [p.dict() for p in
                                            self.identity.get_all_peers()]})

    async def _send_handshake(self, target_did: str):
        hs = {
            "type": "handshake",
            "v": "1.0",
            "sender_id": self.identity.did,
            "sender_alias": self.identity.alias,
            "public_key_b64": self.crypto.public_key_b64,
            "target_id": target_did,
            "timestamp": time.time(),
            "payload": "",
            "id": f"hs-{time.time()}",
            "ttl": 1,
            "hops": 0,
            "seen_by": [],
        }
        raw = json.dumps(hs).encode()
        for channel in self.channels.values():
            await channel.send(target_did, raw)

    async def _handle_handshake(self, data: dict):
        sender_did = data.get("sender_id", "")
        if sender_did == self.identity.did:
            return
        pub_key = data.get("public_key_b64", "")
        alias = data.get("sender_alias", "unknown")
        
        # Suppress spam: only broadcast 'ready' on first handshake
        known = next((p for p in self.identity.get_all_peers() if p.did == sender_did), None)
        
        self.identity.register_peer(sender_did, alias, pub_key, "relay")

        if not known:
            await self.ui_broadcast({
                "type": "peer_ready",
                "did": sender_did,
                "alias": alias,
            })

        # Retry any buffered shards now that we have sender's public key
        if self.assembler:
            await self.assembler.retry_assembly_for_sender(sender_did)

    async def _handle_shard(self, data: dict):
        from backend.protocol import ShardPacket
        shard = ShardPacket(**data)

        # Are we the final destination?
        if not shard.remaining_path:
            # Empty remaining_path — we are the receiver
            print(f">>> ASSEMBLING shard {shard.shard_index}/{shard.total_shards} msg={shard.msg_id[:8]}")
            if self.assembler is None:
                logger.warning(f"Shard {shard.msg_id[:8]} arrived before assembler ready — dropping (no user logged in)")
                return
            await self.assembler.receive_shard(
                shard, send_ack_fn=self._send_ack
            )
        else:
            # We are a relay — forward shard to bus; bus will pop remaining_path[0]
            next_hop = shard.remaining_path[0]
            print(f">>> RELAY: forwarding shard {shard.shard_index} to {next_hop['to_did'][:16]}")

            await asyncio.sleep(shard.jitter_ms / 1000.0)

            await self.admin_queue.put(json.dumps({
                "type": "shard_received",
                "msg_id": shard.msg_id,
                "shard_index": shard.shard_index,
                "at_node": self.node_id,
                "forwarding": True,
                "next_hop": next_hop["to_did"][:16],
            }))

            raw = shard.model_dump_json().encode()
            for channel in self.channels.values():
                success = await channel.send(next_hop["to_did"], raw)
                if success:
                    break

    async def _send_ack(self, msg_id: str, shard_index: int,
                         total_shards: int, sender_did: str):
        ack = {
            "type": "shard_ack",
            "v": "1.0",
            "msg_id": msg_id,
            "shard_index": shard_index,
            "total_shards": total_shards,
            "ack_target_did": sender_did,
            "received_by": self.identity.did,
            "timestamp": time.time(),
        }
        raw = json.dumps(ack).encode()
        for channel in self.channels.values():
            await channel.send(sender_did, raw)
            break

    async def _handle_text(self, data: dict):
        """Handle a direct (non-sharded) text message."""
        target_id = data.get("target_id")
        if target_id != self.identity.did:
            return
        try:
            sender_did = data.get("sender_id", "")
            plaintext = self.crypto.decrypt(data["payload"], sender_did)
            await self.ui_broadcast({
                "type": "message",
                "from_did": sender_did,
                "from_alias": data.get("sender_alias", "unknown"),
                "text": plaintext,
                "msg_id": data.get("id", ""),
                "timestamp": data.get("timestamp", time.time()),
            })
        except Exception as e:
            logger.warning(f"Decryption failed: {e}")

    async def _on_message_assembled(self, result: dict):
        """Called by ShardAssembler when a message is ready."""
        self.assembled_messages.append(result)
        sender_did = result.get("sender_did", "")
        peer = next((p for p in self.identity.get_all_peers()
                     if p.did == sender_did), None)
        alias = peer.alias if peer else sender_did[:16]
        await self.ui_broadcast({
            "type": "message",
            "from_did": sender_did,
            "from_alias": alias,
            "text": result["plaintext"],
            "msg_id": result["msg_id"],
            "timestamp": time.time(),
            "via_shards": True,
            "shards_received": result["shards_received"],
        })

    async def send_sharded(self, plaintext: str, recipient_did: str):
        """
        Main send path. Splits message into shards, routes via
        disjoint paths. Falls back to direct send only if no relay paths exist.
        """
        all_paths = self.peer_graph.find_paths(
            self.identity.did, recipient_did, max_paths=8
        )

        print(f">>> PATHS to {recipient_did[:20]}: {len(all_paths)} found")
        print(f">>> GRAPH edges: {list(self.peer_graph._graph.edges())}")
        if not all_paths:
            # Truly no paths in the graph — try direct as last resort
            await self._send_direct(plaintext, recipient_did)
            return

        # Use however many paths we have (1 or 2)
        n = min(2, len(all_paths))
        k = n
        selected = self.path_selector.select(all_paths, n, self.peer_graph)

        shards, msg_id = self.shredder.shred(
            plaintext, recipient_did, selected, n=n, k=k,
            sender_did=self.identity.did
        )

        await self.admin_queue.put(json.dumps({
            "type": "shard_sent",
            "node_id": self.node_id,
            "msg_id": msg_id,
            "total_shards": n,
            "paths": [
                [h["to_did"][:12] for h in path]
                for path in selected
            ],
        }))

        for shard, path in zip(shards, selected):
            first_hop = path[0]
            await self.shredder.dispatch_with_tracking(
                shard, first_hop,
                dispatch_fn=self._dispatch_shard_hop
            )

    async def _dispatch_shard_hop(self, shard, hop: dict) -> bool:
        print(f">>> DISPATCH shard to hop={hop['to_did'][:20]}")
        raw = shard.model_dump_json().encode()
        for channel in self.channels.values():
            success = await channel.send(hop["to_did"], raw)
            if success:
                return True
        return False

    async def _send_direct(self, plaintext: str, recipient_did: str):
        """Direct encrypted send when no relay path available."""
        import uuid
        ciphertext = self.crypto.encrypt(plaintext, recipient_did)
        packet = {
            "type": "text",
            "v": "1.0",
            "sender_id": self.identity.did,
            "sender_alias": self.identity.alias,
            "target_id": recipient_did,
            "payload": ciphertext,
            "timestamp": time.time(),
            "id": str(uuid.uuid4()),
            "ttl": 3,
            "hops": 0,
            "seen_by": [],
        }
        raw = json.dumps(packet).encode()
        for channel in self.channels.values():
            await channel.send(recipient_did, raw)

    async def close(self):
        for channel in self.channels.values():
            await channel.close()
