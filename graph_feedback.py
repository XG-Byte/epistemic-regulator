# -*- coding: utf-8 -*-
"""反馈写回认知图：结果节点、纠错事实、假设更新。"""
from __future__ import annotations

from cognitive_graph import CognitiveGraph


class GraphFeedback:
    def __init__(self, graph: CognitiveGraph, task_id: str, memory_ttl: float = 3600.0):
        self.graph = graph
        self.task_id = task_id
        self.memory_ttl = memory_ttl

    def record(self, outcome: float, correction: str | None = None,
               assumption_ids: list[str] | None = None) -> str:
        # 1) 结果记忆节点
        nid = self.graph.add_node(
            "memory", "outcome=%.2f" % outcome,
            meta={"outcome": outcome}, ttl=self.memory_ttl,
        )
        self.graph.add_edge(nid, self.task_id, "about")

        ids = assumption_ids or []

        # 2) 纠错事实
        if correction:
            fid = self.graph.add_node("fact", correction, meta={"source": "feedback"})
            for aid in ids:
                self.graph.add_edge(fid, aid, "contradicts", 1.0)

        # 3) 结果差 → 上调假设失败概率
        if outcome < 0.5:
            for aid in ids:
                if aid not in self.graph.nodes:
                    continue
                p = self.graph.nodes[aid].meta.get("p_fail", 0.5)
                self.graph.update(aid, p_fail=min(1.0, p + 0.1))

        return nid
