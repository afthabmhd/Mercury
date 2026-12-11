"""The simulated network: a WebSocket hub that stands in for radio links.

The bus delivers packets only between nodes that are neighbours in the
topology, and applies the faults set from the dashboard. It never holds a key,
so to the messages it carries it is just another untrusted relay.

Control frames (register, event) and topology updates describe the simulation
itself, so faults do not affect them.
"""

import asyncio
import json
import logging
import random
import time
from collections import deque
from dataclasses import asdict, dataclass

import websockets

from core.crypto import verify

logger = logging.getLogger("mercury.bus")

BUS_HOST = "127.0.0.1"
BUS_PORT = 9999
MAX_FRAME = 256 * 1024

DIAMOND = {
    "node_0": ["node_1", "node_2"],
    "node_1": ["node_0", "node_3"],
    "node_2": ["node_0", "node_3"],
    "node_3": ["node_1", "node_2"],
}


@dataclass
class ChaosConfig:
    drop_rate: float = 0.0
    extra_latency_ms: int = 0
    disconnected: bool = False


class EventHub:
    """Fan-out to any number of listeners. A slow listener loses old events
    instead of blocking the network."""

    def __init__(self, history: int = 200):
        self._recent: deque[dict] = deque(maxlen=history)
        self._listeners: set[asyncio.Queue] = set()

    def publish(self, event: dict) -> None:
        event = {"at": time.time(), **event}
        self._recent.append(event)
        for queue in self._listeners:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(event)

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        for event in self._recent:
            queue.put_nowait(event)
        self._listeners.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._listeners.discard(queue)


class VirtualNetworkBus:
    def __init__(self, host: str = BUS_HOST, port: int = BUS_PORT,
                 topology: dict[str, list[str]] = DIAMOND,
                 link_latency_ms: tuple[int, int] = (0, 0)):
        self.host, self.port = host, port
        self.topology = topology
        self.events = EventHub()
        self._link_latency = link_latency_ms
        self._sockets: dict[str, object] = {}
        self._profiles: dict[str, dict] = {}  # node_id -> signed registration
        self._chaos = {node: ChaosConfig() for node in topology}
        self._tasks: set[asyncio.Task] = set()
        self._server = None

    async def start(self) -> None:
        self._server = await websockets.serve(self._serve, self.host, self.port,
                                              max_size=MAX_FRAME)
        self.port = self._server.sockets[0].getsockname()[1]
        logger.info("bus listening on ws://%s:%s", self.host, self.port)

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        self._server.close()
        await self._server.wait_closed()

    # -- connections ------------------------------------------------------

    async def _serve(self, ws) -> None:
        node_id = None
        try:
            async for raw in ws:
                try:
                    data = json.loads(raw)
                    kind = data.get("type")
                except (ValueError, AttributeError):
                    continue
                if kind == "register":
                    if not self._valid_registration(data, node_id):
                        await ws.close(1008, "invalid registration")
                        return
                    node_id = data["node_id"]
                    self._sockets[node_id] = ws
                    self._profiles[node_id] = data
                    await self._broadcast_topology()
                elif node_id is None:
                    await ws.close(1008, "register first")
                    return
                elif kind == "event":
                    if isinstance(data.get("event"), dict):
                        self.events.publish({**data["event"], "node_id": node_id})
                elif kind in ("shard", "ack"):
                    self._spawn(self._forward(data, node_id))
        except websockets.ConnectionClosed:
            pass
        finally:
            if node_id and self._sockets.get(node_id) is ws:
                del self._sockets[node_id], self._profiles[node_id]
                await self._broadcast_topology()

    def _valid_registration(self, data: dict, current: str | None) -> bool:
        node_id = data.get("node_id")
        return (node_id in self.topology and current in (None, node_id)
                and (current == node_id or node_id not in self._sockets)
                and verify(data, data.get("did")))

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # -- routing ----------------------------------------------------------

    async def _forward(self, packet: dict, origin: str) -> None:
        """Carry a packet one hop, to the first DID in remaining_path."""
        path = packet.get("remaining_path")
        if not isinstance(path, list) or not path:
            return
        target = next((n for n, p in self._profiles.items() if p["did"] == path[0]), None)
        if target not in self.topology[origin]:
            return

        hop = {"type": "hop", "kind": packet["type"], "msg_id": packet.get("msg_id"),
               "shard_index": packet.get("shard_index"), "from": origin, "to": target}
        chaos = self._chaos[origin]
        if self._is_down(origin) or self._is_down(target) or random.random() < chaos.drop_rate:
            self.events.publish({**hop, "dropped": True})
            return

        started = time.perf_counter()
        delay = random.uniform(*self._link_latency) + chaos.extra_latency_ms
        if delay:
            await asyncio.sleep(delay / 1000)
        ws = self._sockets.get(target)
        if ws is None or self._is_down(target):
            self.events.publish({**hop, "dropped": True})
            return
        try:
            await ws.send(json.dumps({**packet, "remaining_path": path[1:]}))
        except websockets.ConnectionClosed:
            self.events.publish({**hop, "dropped": True})
            return
        latency = (time.perf_counter() - started) * 1000
        self.events.publish({**hop, "dropped": False, "latency_ms": round(latency, 1)})

    def _is_down(self, node_id: str) -> bool:
        return self._chaos[node_id].disconnected

    # -- topology ---------------------------------------------------------

    def links(self) -> list[tuple[str, str]]:
        """Working links, each listed once."""
        up = {n for n in self._sockets if not self._is_down(n)}
        return sorted({tuple(sorted((a, b))) for a in up for b in self.topology[a] if b in up})

    async def _broadcast_topology(self) -> None:
        frame = json.dumps({
            "type": "topology",
            "nodes": [{**p, "online": not self._is_down(n)} for n, p in self._profiles.items()],
            "links": self.links(),
        })
        for ws in list(self._sockets.values()):
            try:
                await ws.send(frame)
            except websockets.ConnectionClosed:
                pass
        self.events.publish({"type": "topology_changed"})

    def graph(self) -> dict:
        """Snapshot for the dashboard."""
        nodes = []
        for node_id in self.topology:
            profile = self._profiles.get(node_id)
            nodes.append({
                "node_id": node_id,
                "did": profile and profile["did"],
                "label": profile["label"] if profile else node_id,
                "alias": profile and profile["alias"],
                "role": profile["role"] if profile else "relay",
                "online": bool(profile) and not self._is_down(node_id),
                "chaos": asdict(self._chaos[node_id]),
            })
        every_link = {tuple(sorted((a, b))) for a, bs in self.topology.items() for b in bs}
        up = set(self.links())
        return {"nodes": nodes,
                "links": [{"source": a, "target": b, "up": (a, b) in up}
                          for a, b in sorted(every_link)]}

    async def set_chaos(self, node_id: str, config: ChaosConfig) -> None:
        if node_id not in self._chaos:
            raise KeyError(node_id)
        self._chaos[node_id] = config
        self.events.publish({"type": "chaos", "node_id": node_id, **asdict(config)})
        await self._broadcast_topology()


class VirtualBusChannel:
    """A node's connection to the bus. Reconnects until closed."""

    def __init__(self, node_id: str, host: str = BUS_HOST, port: int = BUS_PORT):
        self.node_id = node_id
        self._url = f"ws://{host}:{port}"
        self._ws = None
        self._task: asyncio.Task | None = None

    def start(self, registration, on_packet, on_disconnect) -> None:
        """`registration()` returns the signed frame to introduce this node with."""
        self._registration = registration
        self._task = asyncio.create_task(self._run(on_packet, on_disconnect))

    async def _run(self, on_packet, on_disconnect) -> None:
        while True:
            try:
                async with websockets.connect(self._url, max_size=MAX_FRAME) as ws:
                    await ws.send(json.dumps(self._registration()))
                    self._ws = ws
                    async for raw in ws:
                        try:
                            await on_packet(json.loads(raw))
                        except Exception:
                            logger.exception("%s: could not handle a packet", self.node_id)
            except (OSError, websockets.WebSocketException):
                pass
            finally:
                was_connected, self._ws = self._ws is not None, None
            if was_connected:
                await on_disconnect()
            await asyncio.sleep(0.5)

    async def register(self) -> None:
        await self.send(self._registration())

    async def send(self, frame: dict) -> bool:
        if self._ws is None:
            return False
        try:
            await self._ws.send(json.dumps(frame))
            return True
        except websockets.ConnectionClosed:
            return False

    async def close(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
