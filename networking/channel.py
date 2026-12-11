# networking/channel.py

from abc import ABC, abstractmethod
from core.path_router import ChannelMetrics


class Channel(ABC):
    name: str = "base"

    @abstractmethod
    async def start(self, local_did: str, on_receive):
        """Start listening. on_receive(raw_bytes) called on incoming data."""

    @abstractmethod
    async def send(self, target_did: str, data: bytes) -> bool:
        """Send bytes to target. Returns True on success."""

    @abstractmethod
    async def close(self):
        """Gracefully close the channel."""

    @abstractmethod
    def get_metrics(self) -> ChannelMetrics:
        """Return current performance metrics for this channel."""
