# core/fusion.py

from dataclasses import dataclass
from core.path_router import ChannelMetrics


class FusionEngine:
    """
    Scores individual channels and returns the best one for a direct send.
    Used when the mesh is too small for meaningful sharding (< 2 relay nodes).
    """

    W_RELIABILITY = 0.40
    W_LATENCY     = 0.35
    W_BANDWIDTH   = 0.15
    W_COST        = 0.10

    def score(self, metrics: ChannelMetrics) -> float:
        if not metrics.is_active:
            return 0.0
        rel   = (1.0 - metrics.packet_loss) * 100.0
        lat   = max(0.0, 100.0 - metrics.latency_ms / 50.0)
        bw    = min(100.0, (metrics.bandwidth_bps / 1_000_000) * 100)
        cost  = max(0.0, 100.0 - metrics.cost_per_byte * 1000)
        return (self.W_RELIABILITY * rel + self.W_LATENCY * lat +
                self.W_BANDWIDTH * bw + self.W_COST * cost)

    def best_channel(self, channels: dict[str, ChannelMetrics]) -> str | None:
        """Returns the name of the highest-scoring active channel."""
        best_name = None
        best_score = -1.0
        for name, metrics in channels.items():
            s = self.score(metrics)
            if s > best_score:
                best_score = s
                best_name = name
        return best_name
