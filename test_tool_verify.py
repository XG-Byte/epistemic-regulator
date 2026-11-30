# -*- coding: utf-8 -*-
"""Tool 闭环：诊断 EXPIRED → 外部重验证 → 旧版本废弃 + 新版本入库 → 再问即答。

这条链是「缺口诊断」真正兑现的地方：如果 tool 不能把库修好，
EXPIRED 就只是一个更精致的借口。
"""
import logging
import time
import unittest

from brain.coverage import GapKind
from brain.dualstore import KnowledgeDoc, KnowledgeStore, MemoryStore
from brain.retrieval import DualStoreRetriever, Need
from brain.verify import (KnowledgeRefresher, MockExternalVerifier,
                          format_ref, parse_ref)
from evoc_engine import (Action, Assumption, Environment, EVOCEngine,
                         format_diagnosis, preferred_action)


class MockSolver:
    def sample(self, k):
        return [0.5] * k


def make_engine(verifier=None):
    env = Environment(max_asks=1, max_reason=4, max_tool=3,
                      lambda_h=0.4, lambda_c=1.0)
    eng = EVOCEngine(env, MockSolver(), knowledge_verifier=verifier)
    eng.state.assumptions = [
        Assumption(text="手续费", p_fail=0.6, delta_u=1.0,
                   user_can_resolve=True)]
    return eng


def expired_store(days=20, text="手续费按万分之三"):
    k = KnowledgeStore()
    k.ingest(KnowledgeDoc(
        doc_id="sop/fees.md", section="chunk_02", text=text,
        effective_to=time.time() - days * 86400))
    return k


def bundle(k):
    return DualStoreRetriever(k, MemoryStore()).retrieve(
        [Need("fee", "手续费")])


def targets_of(b):
    return [(e["need"], e["ref"], e.get("severity", 0.0))
            for e in b.candidate_but_filtered if e["reason"] == "expired"]


class TestRefParsing(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_ref("sop/a.md#chunk_02"), ("sop/a.md", "chunk_02", 1))
        self.assertEqual(parse_ref("sop/a.md#chunk_02/3"), ("sop/a.md", "chunk_02", 3))
        self.assertIsNone(parse_ref("没有锚点"))

    def test_format_roundtrip(self):
        ref = format_ref("sop/a.md", "chunk_02", 3)
        self.assertEqual(ref, "sop/a.md#chunk_02/3")
        self.assertEqual(parse_ref(ref), ("sop/a.md", "chunk_02", 3))


class TestMockExternalVerifier(unittest.TestCase):
    def test_returns_update_and_cost(self):
        v = MockExternalVerifier({"sop/fees.md#chunk_02": "手续费按万分之五"},
                                 cost=0.05, delay=0.0)
        r = v.verify("手续费", "sop/fees.md#chunk_02")
        self.assertTrue(r.is_updated)
        self.assertEqual(r.new_content, "手续费按万分之五")
        self.assertAlmostEqual(r.cost, 0.05)
        self.assertTrue(r.new_ref.startswith("sop/fees.md#chunk_02@"))

    def test_default_content_when_not_in_table(self):
        v = MockExternalVerifier(delay=0.0)
        r = v.verify("手续费", "sop/fees.md#chunk_02")
        self.assertIn("手续费", r.new_content)


class TestKnowledgeRefresher(unittest.TestCase):
    def test_refresh_deprecates_and_ingests(self):
        k = expired_store()
        v = KnowledgeRefresher(
            MockExternalVerifier({"sop/fees.md#chunk_02": "手续费按万分之五"},
                                 delay=0.0), k)
        r = v.verify("手续费", "sop/fees.md#chunk_02")
        self.assertTrue(r.is_updated)
        self.assertTrue(r.new_ref.endswith("@v2"))
        docs = k.documents()
        self.assertEqual(len(docs), 2)
        old = [d for d in docs if d.version == "v1"][0]
        new = [d for d in docs if d.version == "v2"][0]
        self.assertFalse(old.is_effective())        # 旧版本已废弃
        self.assertTrue(new.is_effective())         # 新版本生效
        self.assertEqual(new.text, "手续费按万分之五")
        self.assertEqual(len(k.candidates()), 1)    # 检索只看得到新的

    def test_unknown_ref_does_not_write(self):
        k = KnowledgeStore()
        v = KnowledgeRefresher(MockExternalVerifier(delay=0.0), k)
        r = v.verify("手续费", "nope.md#chunk_01")
        self.assertFalse(r.is_updated)
        self.assertEqual(len(k), 0)


class TestToolClosesLoop(unittest.TestCase):
    def test_first_pass_picks_tool_and_updates_store(self):
        k = expired_store()
        b = bundle(k)
        self.assertIs(b.coverage.diagnosis, GapKind.EXPIRED)
        self.assertEqual(preferred_action(b.coverage, has_tool=True), "tool")

        eng = make_engine(KnowledgeRefresher(
            MockExternalVerifier({"sop/fees.md#chunk_02": "手续费按万分之五"},
                                 delay=0.0), k))
        eng.set_coverage(b.coverage)
        eng.set_verification_targets(targets_of(b))

        logging.getLogger("evoc").setLevel(logging.INFO)
        with self.assertLogs("evoc", level="INFO") as logs:
            action = eng.step()
        self.assertEqual(action.kind, "tool")
        text = "\n".join(logs.output)
        self.assertIn("缺口类型：EXPIRED -> 偏好动作：tool", text)
        self.assertIn("[Tool] 验证成功，旧版本已废弃，新版本已入库，消耗 0.05",
                      text)

        self.assertEqual(len(k.candidates()), 1)          # 已经修好了
        self.assertAlmostEqual(eng.state.spent_c, 0.05)   # 没有重复计入工具价
        self.assertEqual(len(eng.state.refreshed), 1)

    def test_second_pass_answers_without_extra_spend(self):
        k = expired_store()
        first = bundle(k)
        eng = make_engine(KnowledgeRefresher(
            MockExternalVerifier({"sop/fees.md#chunk_02": "手续费按万分之五"},
                                 delay=0.0), k))
        eng.set_coverage(first.coverage)
        eng.set_verification_targets(targets_of(first))
        self.assertEqual(eng.step().kind, "tool")

        # 同一问题第二次：诊断不再是 EXPIRED，也不需要再做工具动作
        second = bundle(k)
        self.assertFalse(second.coverage.diagnosis is GapKind.EXPIRED)
        self.assertTrue(second.coverage.is_complete)
        self.assertEqual(second.coverage.diagnosis, GapKind.NONE)

        again = make_engine()          # 全新的引擎，只有新覆盖率
        again.set_coverage(second.coverage)
        self.assertLessEqual(again.evoc(Action("tool")), 0)   # 通用工具不再值钱
        self.assertEqual(again.evoc(Action("reason")), float("-inf"))
        self.assertEqual(again.step().kind, "sample")

    def test_tool_without_targets_is_disabled(self):
        eng = make_engine(MockExternalVerifier(delay=0.0))
        eng.set_coverage(bundle(expired_store()).coverage)
        self.assertEqual(eng.evoc(Action("tool")), float("-inf"))

    def test_with_verifier_tool_beats_reason(self):
        b = bundle(expired_store())
        eng = make_engine(MockExternalVerifier(delay=0.0))
        eng.set_coverage(b.coverage)
        eng.set_verification_targets(targets_of(b))
        self.assertGreater(eng.evoc(Action("tool")), eng.evoc(Action("reason")))

    def test_without_verifier_reason_still_wins(self):
        b = bundle(expired_store())
        eng = make_engine()            # 没有验证器
        eng.set_coverage(b.coverage)
        self.assertGreater(eng.evoc(Action("reason")), eng.evoc(Action("tool")))

    def test_verifier_failure_does_not_crash(self):
        class Broken:
            def verify(self, need, ref):
                raise RuntimeError("外部 API 超时")

        b = bundle(expired_store())
        eng = make_engine(Broken())
        eng.set_coverage(b.coverage)
        eng.set_verification_targets(targets_of(b))
        eng.execute(Action("tool"))                # 不抛异常
        self.assertAlmostEqual(eng.state.spent_c, eng.env.c_tool)


if __name__ == "__main__":
    unittest.main(verbosity=2)

