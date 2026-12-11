# networking/virtual_bus.py
# Clean rewrite — correct routing, serialization, and topology management.

import asyncio
import json
import logging
import random
import time
import websockets
from dataclasses import dataclass
from networking.channel import Channel

BUS_PORT = 9999
BUS_HOST = "localhost"

logger = logging.getLogger("mercury.bus")


@dataclass
class ChaosConfig:
    node_id: str
    drop_rate: float = 0.0
    extra_latency_ms: int = 0
    disconnected: bool = False


class VirtualNetworkBus:
    """
    Central in-process bus. Each node connects as a WebSocket TEXT client.
    Routing rules:
      - register: update DID/pubkey mapping, broadcast topology
      - request_topology: send topology directly to that node
      - chaos_control: apply chaos settings
      - ShardPacket (has "remaining_path"): pop remaining_path[0], deliver to that DID
        - if remaining_path is empty: deliver to recipient_did
      - shard_ack: route directly to ack_target_did (bypass topology restriction)
      - Any message with target_id: route to that DID
      - Anything else: broadcast to all allowed neighbours
    """

    DIAMOND_TOPOLOGY = {
        "node_0": ["node_1", "node_2"],
        "node_1": ["node_0", "node_3"],
        "node_2": ["node_0", "node_3"],
        "node_3": ["node_1", "node_2"],
    }

    def __init__(self):
        self._connections: dict[str, websockets.WebSocketServerProtocol] = {}
        self._did_to_node: dict[str, str] = {}
        self._did_to_pubkey: dict[str, str] = {}
        self._chaos: dict[str, ChaosConfig] = {}
        self._server = None
        self._admin_queue: asyncio.Queue | None = None
        self._topo_seq: int = 0  # monotonic counter — gives each topology a unique id

    def set_admin_queue(self, q: asyncio.Queue):
        self._admin_queue = q

    async def start(self):
        self._server = await websockets.serve(
            self._handle_connection, BUS_HOST, BUS_PORT
        )
        logger.info(f"VirtualBus listening on ws://{BUS_HOST}:{BUS_PORT}")
        # Periodically rebroadcast topology so late-joining nodes get updated
        asyncio.create_task(self._periodic_topology_broadcast())

    async def stop(self):
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    async def _periodic_topology_broadcast(self):
        """Rebroadcast topology every 5 seconds to handle late-joining nodes."""
        while True:
            await asyncio.sleep(5.0)
            if self._connections:
                await self._broadcast_topology()

    async def _handle_connection(self, ws, path=None):
        node_id = None
        try:
            # First message must be a register frame
            raw = await ws.recv()
            reg = json.loads(raw)
            if reg.get("type") != "register":
                await ws.close()
                return

            node_id = reg["node_id"]
            did = reg.get("did", "")
            pub_key = reg.get("pub_key", "")

            self._connections[node_id] = ws
            if did:
                self._did_to_node[did] = node_id
            if pub_key and did:
                self._did_to_pubkey[did] = pub_key

            logger.info(f"Bus: node {node_id} ({did[:20] if did else '?'}...) connected")
            await self._broadcast_topology()

            # Process subsequent messages
            async for message in ws:
                await self._route(message, origin_node_id=node_id)

        except websockets.ConnectionClosed:
            pass
        finally:
            if node_id:
                self._connections.pop(node_id, None)
                self._did_to_node = {d: n for d, n in self._did_to_node.items() if n != node_id}
                logger.info(f"Bus: node {node_id} disconnected")
                await self._broadcast_topology()

    def _serialize(self, obj) -> str:
        """Ensure the message is a JSON string."""
        if isinstance(obj, str):
            return obj
        if isinstance(obj, bytes):
            return obj.decode("utf-8")
        if isinstance(obj, dict):
            return json.dumps(obj)
        return str(obj)

    async def _route(self, raw, origin_node_id: str):
        # Apply chaos
        chaos = self._chaos.get(origin_node_id)
        if chaos:
            if chaos.disconnected:
                return
            if random.random() < chaos.drop_rate:
                return
            if chaos.extra_latency_ms > 0:
                await asyncio.sleep(chaos.extra_latency_ms / 1000.0)

        try:
            text = self._serialize(raw)
            data = json.loads(text)
        except Exception:
            return

        msg_type = data.get("type", "")

        # ── Re-registration (pub_key update) ─────────────────────────────
        if msg_type == "register":
            did = data.get("did", "")
            pub_key = data.get("pub_key", "")
            if did:
                # Purge ANY stale DID entries for this node before mapping the
                # new one. When a relay auto-starts it registers a temp DID;
                # when the real user logs in it re-registers with a real DID.
                # Without this cleanup the topology packet contains both DIDs,
                # nodes register the stale DID as a remote peer, and the graph
                # migration can never identify it as the local node's own old DID.
                stale = [d for d, n in self._did_to_node.items()
                         if n == origin_node_id and d != did]
                for stale_did in stale:
                    self._did_to_node.pop(stale_did, None)
                    self._did_to_pubkey.pop(stale_did, None)
                    logger.info(f"Bus: purged stale DID {stale_did[:20]}... for {origin_node_id}")
                self._did_to_node[did] = origin_node_id
            if did and pub_key:
                self._did_to_pubkey[did] = pub_key
                logger.info(f"Bus: updated pub_key for {did[:20]}...")
            await self._broadcast_topology()
            return

        # ── On-demand topology request ─────────────────────────────────
        if msg_type == "request_topology":
            ws = self._connections.get(origin_node_id)
            if ws:
                topo = self._build_topo_packet()
                try:
                    await ws.send(json.dumps(topo))
                except Exception:
                    pass
            return

        # ── Chaos control ──────────────────────────────────────────────
        if msg_type == "chaos_control":
            cfg = data.get("config", {})
            self.apply_chaos(ChaosConfig(**cfg))
            return

        # ── ShardPacket routing ────────────────────────────────────────
        if "remaining_path" in data:
            remaining = data.get("remaining_path", [])
            if remaining:
                # Pop the first hop — deliver to that node
                next_hop = remaining[0]
                next_did = next_hop.get("to_did", "")
                target_node = self._did_to_node.get(next_did)
                if target_node:
                    # Enforce topology
                    if not self._topology_allows(origin_node_id, target_node):
                        logger.debug(f"Bus: topology blocked {origin_node_id} -> {target_node}")
                        return
                    # Mutate: strip the hop we just consumed
                    data["remaining_path"] = remaining[1:]
                    await self._send_to_node(target_node, data)
            else:
                # Empty remaining_path → deliver to final recipient
                target_did = data.get("recipient_did", "")
                target_node = self._did_to_node.get(target_did)
                if target_node:
                    if not self._topology_allows(origin_node_id, target_node):
                        logger.debug(f"Bus: topology blocked final delivery {origin_node_id} -> {target_node}")
                        return
                    await self._send_to_node(target_node, data)
            return

        # ── ACK routing (bypass topology — must flow back to sender) ─────
        if msg_type == "shard_ack":
            target_did = data.get("ack_target_did", "")
            target_node = self._did_to_node.get(target_did)
            if target_node:
                await self._send_to_node(target_node, data)
            return

        # ── Targeted message (handshake, hello, etc.) ─────────────────
        target_did = data.get("target_id", "")
        if target_did:
            target_node = self._did_to_node.get(target_did)
            if target_node and self._topology_allows(origin_node_id, target_node):
                await self._send_to_node(target_node, data)
            elif target_node:
                # Try broadcast for handshake/hello that can't go direct
                await self._broadcast_to_allowed(data, origin_node_id)
            return

        # ── Broadcast (HELLO, topology-agnostic) ─────────────────────
        await self._broadcast_to_allowed(data, origin_node_id)

    def _topology_allows(self, from_node: str, to_node: str) -> bool:
        if from_node not in self.DIAMOND_TOPOLOGY:
            return True  # Unknown node — allow (relax for new dynamic nodes)
        return to_node in self.DIAMOND_TOPOLOGY.get(from_node, [])

    async def _send_to_node(self, node_id: str, data):
        ws = self._connections.get(node_id)
        if ws:
            try:
                msg = json.dumps(data) if isinstance(data, dict) else self._serialize(data)
                await ws.send(msg)
            except Exception:
                pass

    async def _broadcast_to_allowed(self, data, origin_node_id: str):
        allowed = self.DIAMOND_TOPOLOGY.get(origin_node_id, list(self._connections.keys()))
        msg = json.dumps(data) if isinstance(data, dict) else self._serialize(data)
        for node_id in allowed:
            if node_id != origin_node_id:
                ws = self._connections.get(node_id)
                if ws:
                    try:
                        await ws.send(msg)
                    except Exception:
                        pass

    def _build_topo_packet(self) -> dict:
        self._topo_seq += 1
        edges = []
        for src_node, dests in self.DIAMOND_TOPOLOGY.items():
            src_did = next((d for d, n in self._did_to_node.items() if n == src_node), None)
            if not src_did:
                continue
            for dest_node in dests:
                dest_did = next((d for d, n in self._did_to_node.items() if n == dest_node), None)
                if dest_did:
                    edges.append({"from": src_did, "to": dest_did})
        return {
            "type": "topology_update",
            "id": f"topo-{self._topo_seq}",   # unique — prevents dedup dropping it
            "edges": edges,
            "dids": dict(self._did_to_node),
            "pub_keys": dict(self._did_to_pubkey),
        }

    async def _broadcast_topology(self):
        topo = self._build_topo_packet()
        msg = json.dumps(topo)
        for ws in list(self._connections.values()):
            try:
                await ws.send(msg)
            except Exception:
                pass

    # ── Chaos helpers ──────────────────────────────────────────────────
    def apply_chaos(self, config: ChaosConfig):
        self._chaos[config.node_id] = config

    def clear_chaos(self, node_id: str):
        self._chaos.pop(node_id, None)

    def get_chaos(self) -> dict:
        return {k: v.__dict__ for k, v in self._chaos.items()}


class VirtualBusChannel(Channel):
    """
    Client-side channel. Connects a node to the VirtualNetworkBus via WebSocket TEXT frames.
    """

    name = "virtual"

    def __init__(self, node_id: str, node_did: str,
                 bus_host: str = BUS_HOST, bus_port: int = BUS_PORT):
        self._node_id = node_id
        self._node_did = node_did
        self._bus_url = f"ws://{bus_host}:{bus_port}"
        self._ws = None
        self._on_receive = None
        self._recv_task = None
        self._pub_key_b64 = ""
        self._latency_ms = 5.0

    async def start(self, local_did: str, on_receive):
        self._on_receive = on_receive
        pub_key = self._pub_key_b64

        if self._ws is not None:
            # Re-register with updated DID/pubkey
            try:
                await self._ws.send(json.dumps({
                    "type": "register",
                    "node_id": self._node_id,
                    "did": local_did,
                    "pub_key": pub_key,
                }))
            except Exception:
                self._ws = None  # Connection died — reconnect below

        if self._ws is None:
            try:
                self._ws = await websockets.connect(self._bus_url)
                await self._ws.send(json.dumps({
                    "type": "register",
                    "node_id": self._node_id,
                    "did": local_did,
                    "pub_key": pub_key,
                }))
                if self._recv_task:
                    self._recv_task.cancel()
                self._recv_task = asyncio.create_task(self._recv_loop())
            except Exception as e:
                logger.error(f"VirtualBusChannel: failed to connect: {e}")
                return

        # Request fresh topology after a short delay
        asyncio.create_task(self._delayed_topology_request())

    async def _delayed_topology_request(self):
        await asyncio.sleep(2.0)
        if self._ws:
            try:
                await self._ws.send(json.dumps({
                    "type": "request_topology",
                    "node_id": self._node_id,
                }))
            except Exception:
                pass

    async def _recv_loop(self):
        import websockets as _ws
        try:
            async for message in self._ws:
                if self._on_receive:
                    raw = message.encode() if isinstance(message, str) else message
                    try:
                        await self._on_receive(raw)
                    except Exception as e:
                        logger.error(f"VirtualBusChannel: error processing message: {e}")
                        # Continue — do NOT let app-level errors kill the recv loop
        except _ws.ConnectionClosed:
            pass
        except Exception as e:
            logger.error(f"VirtualBusChannel: recv_loop died: {e}")

    async def send(self, target_did: str, data: bytes) -> bool:
        if self._ws is None:
            return False
        try:
            # Always send as TEXT (JSON string), not binary
            text = data.decode("utf-8") if isinstance(data, bytes) else data
            await self._ws.send(text)
            return True
        except Exception:
            return False

    async def close(self):
        if self._recv_task:
            self._recv_task.cancel()
        if self._ws:
            await self._ws.close()

    def get_metrics(self):
        from core.path_router import ChannelMetrics
        return ChannelMetrics(
            latency_ms=self._latency_ms,
            bandwidth_bps=10_000_000,
            packet_loss=0.01,
            cost_per_byte=0.0,
            is_active=self._ws is not None,
        )
