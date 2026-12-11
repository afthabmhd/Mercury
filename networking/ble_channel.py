import asyncio
import logging
from typing import Callable, Awaitable

from networking.channel import Channel
from core.path_router import ChannelMetrics

logger = logging.getLogger("mercury.ble")

# Graceful import for bleak (the standard Python BLE library).
# If it's not installed, the channel simply runs in stub mode without crashing.
try:
    from bleak import BleakClient, BleakScanner
    BLEAK_AVAILABLE = True
except ImportError:
    BLEAK_AVAILABLE = False


class BleChannel(Channel):
    """
    Bluetooth Low Energy (BLE) channel implementation.
    Currently INACTIVE and isolated. Designed to drop in alongside VirtualBusChannel.
    """
    
    name = "ble"

    def __init__(self):
        self._node_did = ""
        self._on_receive = None
        self._is_active = False
        self._clients = {}  # mapping: target_did -> BleakClient (stub)
        self._latency_ms = 150.0  # BLE has higher inherent latency than Wi-Fi

    async def start(self, local_did: str, on_receive: Callable[[bytes], Awaitable[None]]):
        self._node_did = local_did
        self._on_receive = on_receive
        
        if not BLEAK_AVAILABLE:
            logger.warning("Bleak library not installed. BLE channel starting in offline/stub mode.")
        
        self._is_active = True
        logger.info(f"BLE Channel initialized for {local_did[:8]}... (Inactive/Standby)")
        
        # INACTIVE CODE:
        # In a real deployment, we would start a BleakScanner here to continuously 
        # discover nearby nodes broadcasting a specific Mercury GATT Service UUID.
        #
        # asyncio.create_task(self._scan_loop())

    async def _scan_loop(self):
        """Placeholder for background BLE scanning."""
        while self._is_active:
            # INACTIVE CODE:
            # discover = await BleakScanner.discover()
            # for device in discover:
            #     # Parse advertisement data for Mercury DIDs...
            #     pass
            await asyncio.sleep(10)

    async def send(self, target_did: str, data: bytes) -> bool:
        if not self._is_active:
            return False
            
        # logger.debug(f"[BLE] Sending {len(data)} bytes to {target_did[:8]}...")
        
        # INACTIVE CODE:
        # Real implementation would look up the target's MAC address from a local table
        # (populated by _scan_loop), connect via BleakClient, and write to a characteristic.
        #
        # if target_did in self._clients:
        #     client = self._clients[target_did]
        #     try:
        #         # CHAR_UUID would be defined as a constant
        #         await client.write_gatt_char(CHAR_UUID, data)
        #         return True
        #     except Exception as e:
        #         logger.error(f"BLE send failed: {e}")
        #         return False
        
        return False  # Always return False while inactive to force fallback

    async def close(self):
        self._is_active = False
        logger.info("BLE Channel closed.")
        # INACTIVE CODE:
        # for client in self._clients.values():
        #     await client.disconnect()
        # self._clients.clear()

    def get_metrics(self) -> ChannelMetrics:
        # Inform the path router of BLE's specific performance characteristics
        return ChannelMetrics(
            latency_ms=self._latency_ms,
            bandwidth_bps=1_000_000,  # Approx 1 Mbps for BLE 5.0
            packet_loss=0.05,         # Slightly higher drop rate in busy environments
            cost_per_byte=0.0,
            is_active=self._is_active
        )
