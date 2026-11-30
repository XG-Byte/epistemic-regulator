# -*- coding: utf-8 -*-
"""HTTP /think 的 Canary 分流测试。"""
import os
import tempfile
import threading
import unittest

from brain.client import BrainClient
from brain.policy_store import PolicyStore
from brain.server import make_server
from brain.store import Store

FENCE = "用20米篱笆围一块矩形菜地，最大面积是多少？"


class TestCanaryHTTP(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)

        store = Store(self.path)
        ps = PolicyStore(store)
        ps.put("evoc_priors", {"score": 0.5}, "active")
        self.v2 = ps.put("evoc_priors", {"score": 0.8}, "candidate")
        store.close()

        self.httpd, self.brain = make_server(
            self.path, port=0, lambda_h=10.0,
            canary_version=self.v2, canary_fraction=1.0,
            canary_min_samples=1)
        self.brain.canary.begin("a1", "active")
        self.brain.canary.finish("a1", 0.5)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.client = BrainClient("http://127.0.0.1:%d" % self.port)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.brain.close()
        os.remove(self.path)

    def test_route_and_promote(self):
        out = self.client.think(FENCE)
        self.assertEqual(out["canary"]["arm"], "candidate")
        self.assertEqual(out["canary"]["status"], "promoted")
        ps = PolicyStore(self.brain.store)
        self.assertAlmostEqual(ps.active("evoc_priors")["score"], 0.8)

    def test_feedback_unknown_value(self):
        first = self.client.think(FENCE)
        tid = first["task_id"]
        self.client.feedback(tid, kind="unknown_value",
                             unknown_key="capital", value="5000")
        self.assertEqual(
            self.brain.store.task_unknown_values(tid),
            {"capital": "5000"})

    def test_feedback_answer_writes_trace(self):
        self.brain.env.lambda_h = 0.1
        first = self.client.think(FENCE)
        self.assertEqual(first["kind"], "ask")
        tid = first["task_id"]

        self.client.feedback(tid, "c1", "选项")
        second = self.client.think(FENCE, task_id=tid)
        self.assertEqual(second["kind"], "answer")

        rows = [r for r in self.brain.store.canary_tasks("evoc_priors")
                if r["task_id"] == tid]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "terminal")
        self.assertEqual(rows[0]["asks"], 1)

        traces = [t for t in self.brain.store.all_traces()
                  if t["task_id"] == tid and t["gate"] == "feedback"]
        self.assertTrue(traces)
        self.assertEqual(traces[0]["kind"], "answer")


if __name__ == "__main__":
    unittest.main(verbosity=2)
