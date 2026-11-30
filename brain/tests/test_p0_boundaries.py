# -*- coding: utf-8 -*-
"""P0 边界测试：R/K 隔离、每请求运行时、并发、成本独立。"""
import inspect
import threading
import time
import unittest

from brain.core import CannedAnswerer, ExternalBrain
from brain.gateway import DomainGateway
from brain.store import Store
from evoc_engine import Environment


def env():
    return Environment(max_asks=0, lambda_h=10.0, max_samples=2)


class StatefulSolver:
    def __init__(self):
        self.records = []
        self.task = ""
        self.context = []

    def sample(self, k):
        time.sleep(0.02)
        self.records.append({"text": "answer:" + self.task, "score": 0.9})
        return [0.9] * k


class EchoAnswerer:
    def __init__(self, solver):
        self.solver = solver

    def answer(self, state, branch):
        if not self.solver.records:
            return ""
        return max(self.solver.records, key=lambda r: r["score"])["text"]


class TestP0Boundaries(unittest.TestCase):
    def test_second_think_does_not_see_first_answer(self):
        brain = ExternalBrain(env=env(), answerer=CannedAnswerer("答案A"))
        first = brain.think("同一个任务")
        second = brain.think("同一个任务")
        self.assertEqual(first.kind, "answer")
        self.assertNotIn("答案A", " ".join(second.evidence))
        self.assertEqual(len(brain.store.all_episodes()), 0)
        self.assertGreaterEqual(len(brain.store.all_raw_events()), 2)
        traces = brain.store.all_traces()
        self.assertGreaterEqual(len(traces), 2)
        self.assertIn("task_id", traces[0])
        self.assertIn("kind", traces[0])
        brain.close()

    def test_spent_c_independent(self):
        brain = ExternalBrain(env=env(), answerer=CannedAnswerer("A"))
        costs = [brain.think("任务%d" % i).cost for i in range(10)]
        self.assertEqual(len(set(costs)), 1)
        self.assertAlmostEqual(costs[0], 0.05)
        brain.close()

    def test_concurrent_solvers_do_not_cross(self):
        brain = ExternalBrain(
            env=env(),
            solver_factory=StatefulSolver,
            answerer_factory=EchoAnswerer,
        )
        answers = {}

        def run(name):
            answers[name] = brain.think(name).text

        t1 = threading.Thread(target=run, args=("A",))
        t2 = threading.Thread(target=run, args=("B",))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        self.assertEqual(answers, {"A": "answer:A", "B": "answer:B"})
        brain.close()

    def test_search_does_not_touch_raw(self):
        source = inspect.getsource(DomainGateway.search_knowledge)
        self.assertNotIn("raw_events", source)
        store = Store(":memory:")
        store.add_raw_event("episode", "t", "只应留在原始区")
        store.add_fact("知识区条目", meta={"status": "approved"})
        hits = DomainGateway(store).search_knowledge("知识区条目")
        self.assertTrue(any(h["text"] == "知识区条目" for h in hits))
        self.assertFalse(any("原始区" in h["text"] for h in hits))
        store.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
