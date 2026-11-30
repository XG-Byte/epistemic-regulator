# -*- coding: utf-8 -*-
"""检索 + 检索动作的测试。"""
import unittest

from cognitive_graph import CognitiveGraph
from evoc_engine import Action, Assumption, Environment, EVOCEngine


class FixedSolver:
    def sample(self, k):
        return [0.5] * k


def build():
    g = CognitiveGraph()
    task = g.add_node("task", "围菜地四面")
    a = g.add_node("assumption", "四面围", meta={"p_fail": 0.5, "delta_u": 0.5})
    g.add_edge(task, a, "about")
    f1 = g.add_node("fact", "默认四面围")
    g.add_edge(f1, a, "supports", 1.0)
    f2 = g.add_node("fact", "可以靠墙")
    g.add_edge(f2, a, "contradicts", 1.0)
    f3 = g.add_node("fact", "股票行情")
    return g, task, a, f1, f2, f3


class TestRetrieval(unittest.TestCase):
    def test_retrieve_ranks_relevant(self):
        g, task, a, f1, f2, f3 = build()
        res = g.retrieve("靠墙", k=3)
        ids = [n.id for n in res]
        self.assertIn(f2, ids)
        self.assertNotIn(f3, ids)

    def test_retrieve_k(self):
        g, *_ = build()
        self.assertLessEqual(len(g.retrieve("四面", k=2)), 2)

    def test_retrieve_budget(self):
        g, task, a, *_ = build()
        eng = EVOCEngine(Environment(max_retrieve=1), FixedSolver(), graph=g)
        eng.state.retrieves = 1
        self.assertNotIn("retrieve", {x.kind for x in eng.candidates()})
        self.assertEqual(eng.evoc(Action("retrieve", k=5)), float("-inf"))

    def test_no_graph_no_retrieve(self):
        eng = EVOCEngine(Environment(), FixedSolver())
        self.assertNotIn("retrieve", {x.kind for x in eng.candidates()})
        self.assertEqual(eng.evoc(Action("retrieve", k=5)), float("-inf"))

    def test_retrieve_evoc_positive(self):
        g, task, a, *_ = build()
        eng = EVOCEngine(Environment(c_retrieve=0.02), FixedSolver(), graph=g)
        eng.state.scores = [0.5]
        eng.state.query = "默认"
        eng.state.assumptions = [Assumption("四面围", 0.5, 0.5, True, node_id=a)]
        self.assertGreater(eng.evoc(Action("retrieve", k=5)), 0)

    def test_retrieve_activates_evidence(self):
        g, task, a, f1, f2, f3 = build()
        eng = EVOCEngine(Environment(), FixedSolver(), graph=g)
        eng.state.query = "默认"
        self.assertAlmostEqual(eng._graph_p_fail(a, 0.5), 0.5)
        eng.execute(Action("retrieve", k=1))
        self.assertIn(f1, eng.state.retrieved)
        self.assertAlmostEqual(eng._graph_p_fail(a, 0.5), 0.25)


if __name__ == "__main__":
    unittest.main(verbosity=2)
