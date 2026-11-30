# -*- coding: utf-8 -*-
"""反馈写回图的单元测试。"""
import time
import unittest

from cognitive_graph import CognitiveGraph
from evoc_engine import Assumption, Environment, EVOCEngine
from graph_feedback import GraphFeedback


class FixedSolver:
    def sample(self, k):
        return [0.5] * k


def build():
    g = CognitiveGraph()
    task = g.add_node("task", "围菜地")
    a = g.add_node("assumption", "四面围", meta={"p_fail": 0.5})
    g.add_edge(task, a, "about")
    return g, task, a


class TestGraphFeedback(unittest.TestCase):
    def test_record_adds_memory(self):
        g, task, a = build()
        gf = GraphFeedback(g, task)
        nid = gf.record(0.8)
        self.assertEqual(g.nodes[nid].kind, "memory")
        self.assertTrue(any(e.src == nid and e.dst == task and e.kind == "about"
                            for e in g.edges))

    def test_low_outcome_raises_p(self):
        g, task, a = build()
        GraphFeedback(g, task).record(0.2, assumption_ids=[a])
        self.assertAlmostEqual(g.nodes[a].meta["p_fail"], 0.6)

    def test_correction_adds_fact(self):
        g, task, a = build()
        GraphFeedback(g, task).record(0.8, correction="可以靠墙", assumption_ids=[a])
        facts = g.find_by_kind("fact")
        self.assertEqual(len(facts), 1)
        self.assertTrue(any(e.src == facts[0].id and e.dst == a and e.kind == "contradicts"
                            for e in g.edges))

    def test_decay_removes_memory(self):
        g, task, a = build()
        gf = GraphFeedback(g, task, memory_ttl=0.0)
        nid = gf.record(0.8)
        dead = g.decay(now=time.time() + 1)
        self.assertIn(nid, dead)

    def test_engine_records_graph_feedback(self):
        g, task, a = build()
        gf = GraphFeedback(g, task)
        env = Environment(max_samples=1, max_reason=0, max_tool=0)
        eng = EVOCEngine(env, FixedSolver(), graph=g, graph_feedback=gf)
        eng.state.assumptions = [Assumption("四面围", 0.5, 0.5, True, node_id=a)]
        eng.run()
        self.assertGreaterEqual(len(g.find_by_kind("memory")), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
