"""Picks which relays carry each share of a message."""

from itertools import islice

import networkx as nx


class PathRouter:
    """The mesh as this node knows it, plus how reliable each relay has been.

    A path is the list of DIDs after the sender, ending with the recipient.
    """

    def __init__(self, max_hops: int = 4):
        self._graph = nx.Graph()
        self._penalty: dict[str, float] = {}
        self._max_hops = max_hops

    def set_topology(self, dids: list[str], edges: list[tuple[str, str]]) -> None:
        self._graph = nx.Graph()
        self._graph.add_nodes_from(dids)
        self._graph.add_edges_from(edges)
        self._penalty = {d: p for d, p in self._penalty.items() if d in self._graph}

    def record(self, path: list[str], ok: bool) -> None:
        """Remember whether the relays on a path got a share through."""
        for relay in path[:-1]:
            old = self._penalty.get(relay, 0.0)
            self._penalty[relay] = old * 0.5 if ok else min(old + 1.0, 8.0)

    def paths(self, source: str, dest: str, limit: int = 8) -> list[list[str]]:
        """Known paths, most reliable first, then shortest."""
        if source == dest or source not in self._graph or dest not in self._graph:
            return []
        try:
            found = [p[1:] for p in islice(nx.shortest_simple_paths(self._graph, source, dest), limit)
                     if len(p) - 1 <= self._max_hops]
        except nx.NetworkXNoPath:
            return []
        return sorted(found, key=lambda p: (sum(self._penalty.get(r, 0.0) for r in p[:-1]), len(p)))

    def disjoint_paths(self, source: str, dest: str, count: int) -> list[list[str]]:
        """Up to `count` paths that share no relay, so no relay sees two shares."""
        chosen: list[list[str]] = []
        used: set[str] = set()
        for path in self.paths(source, dest):
            relays = set(path[:-1])
            # A second direct path would be the same wire, so allow only one.
            if path in chosen or relays & used:
                continue
            chosen.append(path)
            used |= relays
            if len(chosen) == count:
                break
        return chosen
