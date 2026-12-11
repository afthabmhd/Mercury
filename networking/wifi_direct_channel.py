import asyncio
import logging
from typing import Callable, Awaitable

from networking.channel import Channel
from core.path_router import ChannelMetrics

logger = logging.getLogger("mercury.wifi_direct")


class WifiDirectChannel(Channel):
    """
    Wi-Fi Direct (P2P) channel implementation using local sockets.
    Currently INACTIVE and isolated.
    
    Wi-Fi Direct is primarily negotiated by the host OS (e.g., Android, Linux wpa_supplicant).
    Once the OS groups the devices, they are assigned IPs on a local subnet (like 192.168.49.x).
    This channel assumes the OS layer is connected and uses TCP sockets for data transport.
    """
    
    name = "wifi_direct"
    PORT = 8888

    def __init__(self):
        self._node_did = ""
        self._on_receive = None
        self._is_active = False
        self._server = None
        self._peer_ips = {}  # mapping: target_did -> IP Address string
        self._latency_ms = 15.0

    async def start(self, local_did: str, on_receive: Callable[[bytes], Awaitable[None]]):
        self._node_did = local_did
        self._on_receive = on_receive
        
        # INACTIVE CODE:
        # To activate, we bind an asyncio TCP server to the Wi-Fi Direct interface IP.
        #
        # try:
        #     self._server = await asyncio.start_server(
        #         self._handle_client, '0.0.0.0', self.PORT
        #     )
        # except Exception as e:
        #     logger.error(f"Failed to bind Wi-Fi Direct socket: {e}")
        #     return
        
        self._is_active = True
        logger.info(f"Wi-Fi Direct Channel initialized for {local_did[:8]}... (Inactive/Standby)")

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        """Placeholder for incoming TCP connections over Wi-Fi Direct."""
        try:
            while self._is_active:
                # Read 4KB chunks at a time (tune based on max ShardPacket size)
                data = await reader.read(4096)
                if not data:
                    break  # Connection closed by peer
                if self._on_receive:
                    await self._on_receive(data)
        except Exception as e:
            logger.error(f"Wi-Fi Direct connection error: {e}")
        finally:
            writer.close()
            await writer.wait_closed()

    async def send(self, target_did: str, data: bytes) -> bool:
        if not self._is_active:
            return False
            
        # logger.debug(f"[WiFi-Direct] Sending {len(data)} bytes to {target_did[:8]}...")
        
        # INACTIVE CODE:
        # Real implementation requires mapping DIDs to local IPs on the P2P subnet.
        # This mapping is usually built during the HELLO broadcast phase.
        #
        # ip_address = self._peer_ips.get(target_did)
        # if not ip_address:
        #     return False
        # 
        # try:
        #     # Open ephemeral connection to the target's Wi-Fi Direct port
        #     reader, writer = await asyncio.open_connection(ip_address, self.PORT)
        #     writer.write(data)
        #     await writer.drain()
        #     writer.close()
        #     await writer.wait_closed()
        #     return True
        # except Exception as e:
        #     logger.error(f"Wi-Fi Direct send failed to {ip_address}: {e}")
        #     return False
            
        return False  # Always return False while inactive to force fallback

    async def close(self):
        self._is_active = False
        if self._server:
            self._server.close()
            await self._server.wait_closed()
        logger.info("Wi-Fi Direct Channel closed.")

    def get_metrics(self) -> ChannelMetrics:
        # Inform the path router of Wi-Fi Direct's specific performance characteristics
        return ChannelMetrics(
            latency_ms=self._latency_ms,
            bandwidth_bps=50_000_000,  # Approx 50 Mbps (very fast)
            packet_loss=0.01,          # Very reliable
            cost_per_byte=0.0,
            is_active=self._is_active
        )
