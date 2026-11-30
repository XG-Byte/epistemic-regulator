# -*- coding: utf-8 -*-
"""AgentController：把原子 think 包成一轮对话。

单元测试用脚本化 stub 验证循环/熔断/日志；
集成测试用真实 ExternalBrain 跑「过期 → 核对 → 直接答复」。
"""
import json
import time
import unittest
from types import SimpleNamespace

from brain.agent_loop import CHECKING, COMPLETED, AgentController
from brain.core import ExternalBrain
from brain.dualstore import KnowledgeDoc, KnowledgeStore
from brain.verify import KnowledgeRefresher, MockExternalVerifier
from constraint_extractor import ConstraintExtractor


# ---------------------------------------------------------------- stubs
class _Cov:
    def __init__(self, diagnosis="none"):
        self.diagnosis = SimpleNamespace(value=diagnosis)


class _Out:
    def __init__(self, text, kind="answer"):
        self.text = text
        self.kind = kind


class StubBrain:
    def __init__(self, script):
        self.script = script
        self.calls = 0
        self.last_coverage = None
        self.engine = SimpleNamespace(state=SimpleNamespace(refreshed=[]))

    def think(self, query):
        step = self.script[min(self.calls, len(self.script) - 1)]
        self.calls += 1
        self.engine.state.refreshed = list(step.get("refreshed", ()))
        self.last_coverage = _Cov(step.get("diagnosis", "none"))
        return _Out(step.get("text", ""), step.get("kind", "answer"))


# ---------------------------------------------------------------- unit
class TestLoopMechanics(unittest.TestCase):
    def test_no_refresh_is_single_pass(self):
        logs = []
        b = StubBrain([{"text": "直接答案"}])
        r = AgentController(b, log=logs.append).chat("问题")
        self.assertEqual(r.loops, 1)
        self.assertEqual(r.text, "直接答案")
        self.assertFalse(r.degraded)
        self.assertEqual(logs, [])          # 没核对过，不刷体验日志

    def test_refresh_triggers_retry_and_hides_intermediate(self):
        logs = []
        b = StubBrain([
            {"text": "（低置信）按旧值", "refreshed": [("fee", "a#c1", "a#c1@v2")]},
            {"text": "最终答案", "diagnosis": "none"},
        ])
        r = AgentController(b, log=logs.append).chat("手续费多少")
        self.assertEqual(b.calls, 2)
        self.assertEqual(r.loops, 2)
        self.assertEqual(r.text, "最终答案")      # 中间那一轮没露给用户
        self.assertEqual(len(r.outputs), 2)      # 但要留给审计
        self.assertEqual(logs, [CHECKING, COMPLETED])
        self.assertFalse(r.degraded)

    def test_circuit_breaker_degrades_after_max_loops(self):
        logs = []
        b = StubBrain([{"text": "还是旧数据",
                        "refreshed": [("fee", "a#c1", "a#c1@v2")]}])
        r = AgentController(b, log=logs.append).chat("手续费")
        self.assertEqual(b.calls, 3)             # 恰好熔断，没有第 4 次
        self.assertEqual(r.loops, 3)
        self.assertTrue(r.degraded)
        self.assertIn("[降级]", r.text)
        self.assertEqual(logs[-1], COMPLETED)

    def test_ask_is_terminal(self):
        logs = []
        b = StubBrain([{"text": "请问你所在地区？", "kind": "ask",
                        "refreshed": [("x", "a#c1", "a#c1@v2")]}])
        r = AgentController(b, log=logs.append).chat("问题")
        self.assertEqual(b.calls, 1, "已经决定问人，不该继续烧循环")
        self.assertEqual(r.kind, "ask")
        self.assertEqual(logs, [])

    def test_custom_max_loops(self):
        b = StubBrain([{"text": "x", "refreshed": [("a", "b", "c")]}])
        r = AgentController(b, max_loops=1, log=lambda *_: None).chat("q")
        self.assertEqual(b.calls, 1)
        self.assertTrue(r.degraded)


# ---------------------------------------------------------------- 集成
class FeeLLM:
    """把「手续费」抽成一条可检索的约束（默认 MockLLM 只认篱笆题）。"""

    def complete(self, prompt):
        return json.dumps([
            {"text": "手续费按现行标准收取", "impact": 0.95,
             "uncertainty": 0.3, "resolvable": 0.6, "cluster": "fee",
             "is_root": True, "key": "fee", "owner": "ai",
             "scope": "universal", "kind": "definition"},
        ], ensure_ascii=False)


class EchoAnswerer:
    """答案取决于当前覆盖率：不完整就报低置信，完整才给结论。"""

    def __init__(self):
        self.seen = []

    def answer(self, state, branch):
        cov = getattr(state, "coverage", None)
        self.seen.append(cov)
        if cov is not None and getattr(cov, "is_complete", False):
            return "手续费按万分之五收取（已核对最新版本）"
        return "（数据待核对）暂按旧值"


class TestClosedLoop(unittest.TestCase):
    def setUp(self):
        self.k = KnowledgeStore()
        self.k.ingest(KnowledgeDoc(
            doc_id="sop/fees.md", section="chunk_02",
            text="手续费按万分之三收取", answers=("fee",),
            effective_to=time.time() - 20 * 86400))
        self.verifier = KnowledgeRefresher(
            MockExternalVerifier({"sop/fees.md#chunk_02": "手续费按万分之五收取"},
                                 cost=0.05, delay=0.0), self.k)
        self.answerer = EchoAnswerer()
        self.brain = ExternalBrain(
            db_path=":memory:", knowledge_store=self.k,
            extractor=ConstraintExtractor(FeeLLM()),
            verifier=self.verifier, answerer=self.answerer)

    def tearDown(self):
        self.brain.close()

    def test_chat_returns_fresh_answer_in_one_turn(self):
        logs = []
        ctl = AgentController(self.brain, log=logs.append)
        reply = ctl.chat("手续费按多少收取？")

        self.assertEqual(reply.loops, 2, "应自动重跑一轮")
        self.assertIn("万分之五", reply.text)
        self.assertNotIn("数据待核对", reply.text, "中间态不该露给用户")
        self.assertFalse(reply.degraded)
        self.assertEqual(logs, [CHECKING, COMPLETED])

        # 知识库确实被修好了：v1 废弃、v2 生效
        docs = self.k.documents()
        self.assertEqual(len(docs), 2)
        self.assertFalse([d for d in docs if d.version == "v1"][0].is_effective())
        self.assertTrue([d for d in docs if d.version == "v2"][0].is_effective())

        # 第一轮答案确实是「低置信」，第二轮才是结论
        self.assertEqual([c.is_complete for c in self.answerer.seen],
                         [False, True])

    def test_second_chat_is_single_pass(self):
        ctl = AgentController(self.brain, log=lambda *_: None)
        first = ctl.chat("手续费按多少收取？")
        self.assertEqual(first.loops, 2)

        logs = []
        again = AgentController(self.brain, log=logs.append).chat("手续费按多少收取？")
        self.assertEqual(again.loops, 1, "数据已经修好，不该再循环")
        self.assertEqual(logs, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
