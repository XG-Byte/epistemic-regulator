# -*- coding: utf-8 -*-
"""检索有效性系数 κ 的校准测试。"""
import unittest

from cognitive_graph import CognitiveGraph
from evoc_engine import (
    Action, Assumption, Environment, EVOCEngine, RetrievalCalibrator,
)


class FixedSolver:
    def sample(self, k):
        return [0.5] * k


def build():
    g = CognitiveGraph()
    task = g.add_node("task", "围菜地")
    a = g.add_node("assumption", "四面围", meta={"p_fail": 0.5, "delta_u": 0.5})
    g.add_edge(task, a, "about")
    f = g.add_node("fact", "默认四面围")
    g.add_edge(f, a, "supports", 1.0)
    return g, a, f


class TestRetrievalCalibration(unittest.TestCase):
    def test_calibrator_single(self):
        c = RetrievalCalibrator(0.5)
        c.observe(0.5, 0.25)
        self.assertAlmostEqual(c.kappa, 0.5)

    def test_calibrator_running_mean(self):
        c = RetrievalCalibrator(0.9)
        c.observe(0.5, 0.25)   # obs 0.5 -> kappa 0.5
        c.observe(0.5, 0.4)    # obs 0.2 -> mean 0.35
        self.assertAlmostEqual(c.kappa, 0.35)

    def test_evoc_uses_kappa(self):
        g, a, _ = build()
        env = Environment(c_retrieve=0.0)
        eng = EVOCEngine(env, FixedSolver(), graph=g)
        eng.state.assumptions = [Assumption("四面围", 0.5, 0.5, True, node_id=a)]
        eng.retrieval_calibrator = RetrievalCalibrator(0.8)
        self.assertAlmostEqual(eng.evoc(Action("retrieve", k=1)), 0.2)
        eng.retrieval_calibrator = RetrievalCalibrator(0.5)
        self.assertAlmostEqual(eng.evoc(Action("retrieve", k=1)), 0.125)

    def test_execute_updates_calibrator(self):
        g, a, _ = build()
        cal = RetrievalCalibrator(0.9)
        eng = EVOCEngine(Environment(), FixedSolver(), graph=g,
                         retrieval_calibrator=cal)
        eng.state.query = "默认"
        eng.state.assumptions = [Assumption("四面围", 0.5, 0.5, True, node_id=a)]
        eng.execute(Action("retrieve", k=1))
        self.assertAlmostEqual(cal.kappa, 0.5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
