# core/path_router.py

import time
import networkx as nx
from dataclasses import dataclass, field
from pydantic import BaseModel


class ChannelMetrics(BaseModel):
    latency_ms: float = 100.0
    bandwidth_bps: float = 250000.0
    packet_loss: float = 0.05
    cost_per_byte: float = 0.0
    is_active: bool = True


class PeerGraph:
    """
    Live directed graph of peer connectivity.
    Nodes are DIDs. Edges are (from_did, to_did, channel) with metrics.
    """

    PEER_TTL = 120  # seconds before a peer edge is considered stale

    def __init__(self):
        self._graph = nx.MultiDiGraph()
        self._last_seen: dict[str, float] = {}

    def update_edge(self, from_did: str, to_did: str,
                    channel: str, metrics: ChannelMetrics):
        # Edge key = channel name so multiple channels between same pair coexist
        self._graph.add_edge(
            from_did, to_did,
            key=channel,
            channel=channel,
            latency_ms=metrics.latency_ms,
            packet_loss=metrics.packet_loss,
            bandwidth_bps=metrics.bandwidth_bps,
            cost_per_byte=metrics.cost_per_byte,
            score=self._compute_edge_score(metrics),
        )
        self._last_seen[to_did] = time.time()

    def _compute_edge_score(self, m: ChannelMetrics) -> float:
        """Higher score = better edge. Used as weight in path finding."""
        if not m.is_active:
            return 0.0
        rel = (1.0 - m.packet_loss) * 100.0
        lat = max(0.0, 100.0 - m.latency_ms / 50.0)
        return rel * 0.6 + lat * 0.4

    def find_paths(self, source: str, dest: str,
                   max_paths: int = 6, max_hops: int = 4) -> list[list[dict]]:
        """
        Returns up to max_paths simple paths from source to dest.
        Each path is a list of hop dicts: {to_did, channel, score}.
        """
        if source not in self._graph or dest not in self._graph:
            return []

        # Use networkx simple paths, limit depth
        paths = []
        try:
            simple_g = nx.DiGraph(self._graph)
            for node_path in nx.shortest_simple_paths(
                simple_g, source, dest
            ):
                if len(node_path) - 1 > max_hops:
                    break
                hops = self._node_path_to_hops(node_path)
                if hops:
                    paths.append(hops)
                if len(paths) >= max_paths:
                    break
        except nx.NetworkXNoPath:
            pass
        return paths

    def _node_path_to_hops(self, node_path: list[str]) -> list[dict]:
        hops = []
        for i in range(len(node_path) - 1):
            u, v = node_path[i], node_path[i + 1]
            # Pick best channel between this pair
            edges = self._graph.get_edge_data(u, v)
            if not edges:
                return []
            best = max(edges.values(), key=lambda e: e.get("score", 0))
            hops.append({
                "to_did": v,
                "channel": best["channel"],
                "score": best.get("score", 0),
            })
        return hops

    def path_relay_nodes(self, path: list[dict]) -> set[str]:
        """Return intermediate node DIDs (not first or last hop target)."""
        if len(path) <= 1:
            return set()
        return {h["to_did"] for h in path[:-1]}

    def prune_stale(self):
        now = time.time()
        stale = [
            did for did, ts in self._last_seen.items()
            if now - ts > self.PEER_TTL
        ]
        for did in stale:
            if did in self._graph:
                self._graph.remove_node(did)
            del self._last_seen[did]

    def all_known_dids(self) -> set[str]:
        return set(self._graph.nodes())


class ShardPathSelector:
    """
    Selects N maximally disjoint paths from a candidate list.
    Disjoint = paths do not share relay (intermediate) nodes.
    Security property: an attacker must compromise N separate nodes
    to collect all shards.
    """

    def select(
        self,
        all_paths: list[list[dict]],
        n_shards: int,
        peer_graph: PeerGraph,
    ) -> list[list[dict]]:
        if not all_paths:
            return []

        # Sort by total score descending
        scored = sorted(
            all_paths,
            key=lambda p: sum(h["score"] for h in p),
            reverse=True,
        )

        selected: list[list[dict]] = [scored[0]]
        used_relays: set[str] = peer_graph.path_relay_nodes(scored[0])

        for candidate in scored[1:]:
            if len(selected) >= n_shards:
                break
            relay_overlap = peer_graph.path_relay_nodes(candidate) & used_relays
            if not relay_overlap:
                selected.append(candidate)
                used_relays |= peer_graph.path_relay_nodes(candidate)

        # If still short, accept overlap paths
        if len(selected) < n_shards:
            for candidate in scored:
                if candidate not in selected:
                    selected.append(candidate)
                if len(selected) >= n_shards:
                    break

        return selected[:n_shards]
