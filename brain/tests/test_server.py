# -*- coding: utf-8 -*-
"""HTTP 服务测试。"""
import json
import os
import tempfile
import threading
import unittest

from brain.client import BrainClient
from brain.gateway import DomainGateway
from brain.server import make_server
from constraint_extractor import ConstraintExtractor

FENCE = "用20米篱笆围一块矩形菜地，最大面积是多少？"


class SpyGateway(DomainGateway):
    def __init__(self, store):
        super().__init__(store)
        self.fact_calls = 0

    def add_fact(self, *args, **kwargs):
        self.fact_calls += 1
        return super().add_fact(*args, **kwargs)


class ChoiceLLM:
    def complete(self, prompt):
        if "已有约束" in prompt:
            return "[]"
        return json.dumps([{
            "text": "是否允许靠墙？",
            "choice": {
                "question": "是否允许靠墙？",
                "options": ["四面围", "一边靠墙"],
            },
            "impact": 0.8, "uncertainty": 0.8, "resolvable": 0.9,
            "cluster": "wall", "is_root": True,
        }], ensure_ascii=False)


class TestServer(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.httpd, self.brain = make_server(
            self.path, port=0, lambda_h=0.1,
            extractor=ConstraintExtractor(llm=ChoiceLLM()))
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.client = BrainClient("http://127.0.0.1:%d" % self.port)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.brain.close()
        try:
            os.unlink(self.path)
        except OSError:
            pass

    def test_health(self):
        h = self.client.health()
        self.assertTrue(h["ok"])
        self.assertEqual(h["facts"], 0)

    def test_remember_search(self):
        self.client.remember("fact", "篱笆题默认四面围")
        hits = self.client.search("篱笆围菜地")["hits"]
        self.assertTrue(any("篱笆" in h["text"] for h in hits))

    def test_remember_uses_gateway(self):
        spy = SpyGateway(self.brain.store)
        self.brain.memory.gateway = spy
        self.client.remember("fact", "经网关写入的事实")
        self.assertEqual(spy.fact_calls, 1)

    def test_think_ask(self):
        out = self.client.think(FENCE)
        self.assertEqual(out["kind"], "ask")
        self.assertTrue(any("靠墙" in r for r in out["roots"]))
        self.assertIn("choices", out)

    def test_feedback_loop(self):
        out = self.client.think(FENCE)
        self.assertEqual(out["kind"], "ask")
        tid = out["task_id"]
        first = out["choices"][0]
        cid = first["constraint_id"]
        choice = first["options"][0]
        fb = self.client.feedback(tid, cid, choice)
        self.assertTrue(fb["ok"])
        out2 = self.client.think(FENCE, task_id=tid)
        self.assertEqual(out2["kind"], "answer")
        self.assertIn(choice, out2["text"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
