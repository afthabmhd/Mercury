# networking/loopback.py

import asyncio
import json
import time
from networking.channel import Channel
from core.path_router import ChannelMetrics


class LoopbackChannel(Channel):
    """
    Echoes every text message back as "Echo: <original>".
    Used for single-node pipeline testing.
    """

    name = "loopback"

    def __init__(self):
        self._on_receive = None
        self._local_did = None

    async def start(self, local_did: str, on_receive):
        self._local_did = local_did
        self._on_receive = on_receive

    async def send(self, target_did: str, data: bytes) -> bool:
        asyncio.create_task(self._echo(data))
        return True

    async def _echo(self, data: bytes):
        await asyncio.sleep(0.1)
        try:
            packet = json.loads(data)
            if packet.get("type") == "text":
                original = packet.get("payload", "")
                echo_packet = {
                    "type": "text",
                    "v": "1.0",
                    "sender_id": "did:key:zEchoBot",
                    "sender_alias": "@EchoBot",
                    "target_id": self._local_did,
                    "payload": f"Echo: {original}",
                    "timestamp": time.time(),
                    "id": f"echo-{time.time()}",
                    "ttl": 1,
                    "hops": 0,
                    "seen_by": [],
                }
                if self._on_receive:
                    await self._on_receive(json.dumps(echo_packet).encode())
        except Exception:
            pass

    async def close(self):
        pass

    def get_metrics(self) -> ChannelMetrics:
        return ChannelMetrics(
            latency_ms=1.0,
            bandwidth_bps=1_000_000,
            packet_loss=0.0,
            cost_per_byte=0.0,
            is_active=True,
        )
