# -*- coding: utf-8 -*-
"""图 → 决策的集成测试。"""
import unittest

from cognitive_graph import CognitiveGraph
from evoc_engine import Action, Assumption, Environment, EVOCEngine


class FixedSolver:
    def sample(self, k):
        return [0.5] * k


def build_graph(contradict=False):
    g = CognitiveGraph()
    task = g.add_node("task", "围菜地")
    a = g.add_node("assumption", "四面围", meta={"p_fail": 0.5, "delta_u": 0.5})
    g.add_edge(task, a, "about")
    if contradict:
        f = g.add_node("fact", "可以靠墙")
        g.add_edge(f, a, "contradicts", 1.0)
    else:
        f = g.add_node("fact", "默认四面")
        g.add_edge(f, a, "supports", 1.0)
    c1 = g.add_node("candidate", "25", meta={"score": 1.0})
    c2 = g.add_node("candidate", "50", meta={"score": 0.2})
    g.add_edge(a, c1, "derived_from")
    g.add_edge(a, c2, "derived_from")
    return g, a, f


class TestGraphIntegration(unittest.TestCase):
    def test_p_fail_support(self):
        g, a, f = build_graph(contradict=False)
        eng = EVOCEngine(Environment(lambda_h=0.0), FixedSolver(), graph=g)
        eng.state.retrieved.add(f)
        self.assertAlmostEqual(eng._graph_p_fail(a, 0.5), 0.25)

    def test_p_fail_contradict(self):
        g, a, f = build_graph(contradict=True)
        eng = EVOCEngine(Environment(lambda_h=0.0), FixedSolver(), graph=g)
        eng.state.retrieved.add(f)
        self.assertAlmostEqual(eng._graph_p_fail(a, 0.5), 1.0)

    def test_delta_u_from_candidates(self):
        g, a, _ = build_graph()
        eng = EVOCEngine(Environment(lambda_h=0.0), FixedSolver(), graph=g)
        self.assertAlmostEqual(eng._graph_delta_u(a, 0.5), 0.8)

    def test_ask_evoc_uses_graph(self):
        g, a, f = build_graph(contradict=False)
        eng = EVOCEngine(Environment(lambda_h=0.0), FixedSolver(), graph=g)
        eng.state.retrieved.add(f)
        eng.state.scores = [0.5]
        eng.state.assumptions = [Assumption("四面围", 0.5, 0.5, True, node_id=a)]
        # p_fail=0.25, delta_u=0.8 -> 0.2
        self.assertAlmostEqual(eng.evoc(Action("ask")), 0.2)

    def test_no_graph_uses_base(self):
        eng = EVOCEngine(Environment(lambda_h=0.0), FixedSolver())
        eng.state.scores = [0.5]
        eng.state.assumptions = [Assumption("四面围", 0.5, 0.5, True)]
        self.assertAlmostEqual(eng.evoc(Action("ask")), 0.25)


if __name__ == "__main__":
    unittest.main(verbosity=2)
