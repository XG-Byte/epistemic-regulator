# -*- coding: utf-8 -*-
"""认知图骨架：异构节点 + 语义边 + 子图 + TTL。"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class Node:
    id: str
    kind: str          # task|assumption|candidate|fact|rule|memory
    text: str
    meta: dict = field(default_factory=dict)
    ttl: float | None = None
    created_at: float = field(default_factory=time.time)

    def expired(self, now: float) -> bool:
        return self.ttl is not None and (now - self.created_at) > self.ttl


@dataclass
class Edge:
    src: str
    dst: str
    kind: str          # about|supports|contradicts|derived_from|instance_of|source
    weight: float = 1.0


class CognitiveGraph:
    def __init__(self):
        self.nodes: dict[str, Node] = {}
        self.edges: list[Edge] = []
        self._seq = 0

    # --- 写 ---

    def add_node(self, kind: str, text: str,
                 meta: dict | None = None, ttl: float | None = None) -> str:
        self._seq += 1
        nid = "n%d" % self._seq
        self.nodes[nid] = Node(nid, kind, text, dict(meta or {}), ttl)
        return nid

    def add_edge(self, src: str, dst: str, kind: str, weight: float = 1.0) -> Edge:
        if src not in self.nodes or dst not in self.nodes:
            raise KeyError("node not found")
        for e in self.edges:
            if e.src == src and e.dst == dst and e.kind == kind:
                e.weight = weight
                return e
        e = Edge(src, dst, kind, weight)
        self.edges.append(e)
        return e

    def update(self, node_id: str, **meta) -> None:
        self.nodes[node_id].meta.update(meta)

    # --- 读 ---

    def neighbors(self, node_id: str, kind: str | None = None) -> list[Node]:
        out = []
        for e in self.edges:
            if e.src == node_id and (kind is None or e.kind == kind):
                out.append(self.nodes[e.dst])
            elif e.dst == node_id and (kind is None or e.kind == kind):
                out.append(self.nodes[e.src])
        return out

    def subgraph(self, root_id: str, depth: int = 1) -> tuple[dict[str, Node], list[Edge]]:
        seen = {root_id}
        frontier = [root_id]
        for _ in range(depth):
            nxt = []
            for u in frontier:
                for v in self.neighbors(u):
                    if v.id not in seen:
                        seen.add(v.id)
                        nxt.append(v.id)
            frontier = nxt
        nodes = {i: self.nodes[i] for i in seen}
        edges = [e for e in self.edges if e.src in seen and e.dst in seen]
        return nodes, edges

    def find_by_kind(self, kind: str) -> list[Node]:
        return [n for n in self.nodes.values() if n.kind == kind]

    def query(self, text: str) -> list[Node]:
        return [n for n in self.nodes.values() if text in n.text]

    # --- 混合检索 ---

    @staticmethod
    def _bigrams(s: str) -> set[str]:
        s = "".join(ch for ch in s if "\u4e00" <= ch <= "\u9fff" or ch.isalnum())
        if len(s) < 2:
            return {s} if s else set()
        return {s[i:i + 2] for i in range(len(s) - 1)}

    def retrieve(self, query: str, k: int = 5) -> list[Node]:
        nodes = list(self.nodes.values())
        if not nodes:
            return []
        q = self._bigrams(query)
        now = time.time()
        sims = {}
        for n in nodes:
            nb = self._bigrams(n.text)
            sims[n.id] = len(q & nb) / max(len(q | nb), 1) if q else 0.0
        seeds = sorted(nodes, key=lambda n: -sims[n.id])[:3]
        dist: dict[str, int] = {}
        dq = deque()
        for s in seeds:
            dist[s.id] = 0
            dq.append(s.id)
        while dq:
            u = dq.popleft()
            for v in self.neighbors(u):
                if v.id not in dist:
                    dist[v.id] = dist[u] + 1
                    dq.append(v.id)
        scored = []
        for n in nodes:
            rec = 1.0 / (1.0 + (now - n.created_at) / 3600.0)
            conf = float(n.meta.get("confidence", 1.0))
            prox = 1.0 / (1.0 + dist.get(n.id, 10))
            score = 0.6 * sims[n.id] + 0.2 * rec + 0.2 * conf + 0.3 * prox
            scored.append((score, n))
        scored.sort(key=lambda x: -x[0])
        return [n for _, n in scored[:k]]

    # --- TTL ---

    def decay(self, now: float | None = None) -> list[str]:
        now = time.time() if now is None else now
        dead = [i for i, n in self.nodes.items() if n.expired(now)]
        for i in dead:
            del self.nodes[i]
        self.edges = [e for e in self.edges if e.src in self.nodes and e.dst in self.nodes]
        return dead
