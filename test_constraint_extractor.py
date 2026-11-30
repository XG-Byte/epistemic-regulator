# -*- coding: utf-8 -*-
"""ConstraintExtractor 的测试。"""
import json
import unittest

from constraint_extractor import (
    Constraint, ConstraintExtractor, ConstraintPipeline, MockLLM,
    looks_underspecified,
)
from evoc_engine import Action, Environment, EVOCEngine


class FixedSolver:
    def sample(self, k):
        return [0.5] * k


FENCE = "用20米篱笆围一块矩形菜地，最大面积是多少？"


class SeqLLM:
    def __init__(self, responses):
        self.responses = responses
        self.calls = 0

    def complete(self, prompt):
        r = self.responses[min(self.calls, len(self.responses) - 1)]
        self.calls += 1
        return r


def item(text, impact=0.8, unc=0.2, res=0.9, cluster="c", root=True):
    return {"text": text, "impact": impact, "uncertainty": unc,
            "resolvable": res, "cluster": cluster, "is_root": root}


class TestConstraintExtractor(unittest.TestCase):
    def setUp(self):
        self.ex = ConstraintExtractor(llm=MockLLM())

    def test_extract(self):
        cs = self.ex.extract(FENCE)
        self.assertEqual(len(cs), 5)
        self.assertTrue(all(c.source == "extract" for c in cs))

    def test_find_missing(self):
        first = self.ex.extract(FENCE)
        missing = self.ex.find_missing(FENCE, first)
        self.assertEqual(len(missing), 16)
        self.assertTrue(any("四面" in c.text for c in missing))

    def test_extract_self_consistency(self):
        a = json.dumps([item("A"), item("B")], ensure_ascii=False)
        b = json.dumps([item("A"), item("C")], ensure_ascii=False)
        llm = SeqLLM([a, b])
        ex = ConstraintExtractor(llm=llm)
        cs = ex.extract("t", num_samples=2)
        self.assertEqual(ex.last_stats["samples"], 2)
        self.assertEqual(len(cs), 3)
        self.assertEqual(llm.calls, 2)

    def test_no_resample_when_enough(self):
        a = json.dumps([item("A", 0.8), item("B", 0.6), item("C", 0.5)])
        llm = SeqLLM([a])
        ex = ConstraintExtractor(llm=llm)
        ex.extract("t", num_samples=2)
        self.assertEqual(ex.last_stats["samples"], 1)
        self.assertEqual(llm.calls, 1)

    def test_low_budget_no_resample(self):
        a = json.dumps([item("A"), item("B")])
        llm = SeqLLM([a])
        ex = ConstraintExtractor(llm=llm, lambda_c=10.0)
        ex.extract("t", num_samples=2)
        self.assertEqual(ex.last_stats["samples"], 1)
        self.assertEqual(llm.calls, 1)

    def test_v2_resamples_on_low_uncertainty(self):
        a = json.dumps([item("A", 0.8, 0.2), item("B", 0.7, 0.2),
                        item("C", 0.6, 0.2)])
        b = json.dumps([item("D", 0.8, 0.2)])
        llm = SeqLLM([a, b])
        ex = ConstraintExtractor(llm=llm, trigger="v2")
        ex.extract("t", num_samples=2)
        self.assertEqual(ex.last_stats["samples"], 2)
        self.assertEqual(llm.calls, 2)

    def test_v2_no_resample_with_question(self):
        a = json.dumps([item("A", 0.8, 0.2), item("是否允许借墙", 0.8, 0.8),
                        item("C", 0.6, 0.2)])
        llm = SeqLLM([a])
        ex = ConstraintExtractor(llm=llm, trigger="v2")
        ex.extract("t", num_samples=2)
        self.assertEqual(ex.last_stats["samples"], 1)
        self.assertEqual(llm.calls, 1)

    def test_default_bias(self):
        # 缺失项 ×1.5
        c = Constraint("四面围 vs 一面靠墙", 0.85, 0.35, 0.9,
                       source="missing")
        self.assertAlmostEqual(self.ex.apply_default_bias(c).uncertainty, 0.525)
        # 默认措辞：至少 0.6
        d = Constraint("默认四面围", 0.8, 0.4, 0.9, source="extract")
        self.assertAlmostEqual(self.ex.apply_default_bias(d).uncertainty, 0.6)

    def test_parse_constraint_key(self):
        raw = ('[{"constraint":"四面围 vs 一面靠墙","impact":0.85,'
               '"uncertainty":0.35,"resolvable":0.9,"cluster":"wall",'
               '"is_root":true}]')
        cs = self.ex._parse(raw, "extract")
        self.assertEqual(len(cs), 1)
        self.assertIn("四面", cs[0].text)

    def test_parse_qualitative(self):
        raw = ('[{"item":"是否允许借墙","impact":"高：答案从25变50",'
               '"uncertainty":"高：题目未说明","resolvable":"是：可直接回答",'
               '"cluster":"wall","is_root":true}]')
        cs = self.ex._parse(raw, "missing")
        self.assertEqual(len(cs), 1)
        self.assertAlmostEqual(cs[0].impact, 0.85)
        self.assertAlmostEqual(cs[0].uncertainty, 0.85)
        self.assertAlmostEqual(cs[0].resolvable, 0.9)

    def test_parse_choice(self):
        raw = ('[{"item":"借墙","choice":{"question":"是否允许靠墙？",'
               '"options":["四面围","靠墙"]},"impact":0.8,'
               '"uncertainty":0.8,"resolvable":0.9,"cluster":"wall",'
               '"is_root":true}]')
        cs = self.ex._parse(raw, "missing")
        self.assertEqual(cs[0].text, "是否允许靠墙？")
        self.assertEqual(cs[0].options, ["四面围", "靠墙"])

    def test_choice_question_priority(self):
        stmt = Constraint("陈述", 0.99, 0.6, 1.0, cluster="c", is_root=True)
        ch = Constraint("借墙", 0.7, 0.7, 0.9, cluster="c", is_root=False,
                        options=["四面", "靠墙"])
        roots = self.ex.filter_and_cluster([stmt, ch])
        self.assertEqual(len(roots), 1)
        self.assertEqual(roots[0].options, ["四面", "靠墙"])

    def test_ask_options(self):
        c = Constraint("是否允许靠墙？", 0.8, 0.8, 0.9,
                       options=["四面围", "靠墙"])
        prompt = ConstraintPipeline.ask_prompt([c])
        self.assertIn("四面围 / 靠墙", prompt)

    def test_ask_options_no_double_question(self):
        c = Constraint("是否允许靠墙？", 0.8, 0.8, 0.9,
                       options=["四面围", "靠墙"])
        prompt = ConstraintPipeline.ask_prompt([c])
        self.assertNotIn("？？", prompt)

    def test_select_for_ask_dedup(self):
        a = Constraint("是否允许靠墙？", 0.8, 0.8, 0.9)
        b = Constraint("是否允许靠墙（单边）？", 0.7, 0.8, 0.9)
        c = Constraint("是否允许留门？", 0.6, 0.8, 0.9)
        shown = ConstraintPipeline.select_for_ask([a, b, c], k=2)
        self.assertLessEqual(len(shown), 2)
        self.assertEqual(sum("靠墙" in x.text for x in shown), 1)

    def test_prefer_question_root(self):
        stmt = Constraint("矩形四边均使用篱笆，不考虑借用墙", 0.85, 0.2, 0.9,
                          cluster="boundary", is_root=True, source="extract")
        q = Constraint("是否允许借用墙", 0.85, 0.8, 0.9,
                       cluster="boundary", is_root=True, source="missing")
        roots = self.ex.filter_and_cluster([stmt, q])
        self.assertEqual(len(roots), 1)
        self.assertIn("是否", roots[0].text)

    def test_question_absolute_priority(self):
        # 陈述句分数更高，但同簇有问题句 → 问题句强制当根
        stmt = Constraint("假设四边都围", 0.99, 0.6, 1.0,
                          cluster="c", is_root=True, source="extract")
        q = Constraint("是否允许靠墙", 0.7, 0.7, 0.9,
                       cluster="c", is_root=False, source="extract")
        roots = self.ex.filter_and_cluster([stmt, q])
        self.assertEqual(len(roots), 1)
        self.assertEqual(roots[0].text, "是否允许靠墙")

    def test_all_statements_fallback_to_score(self):
        a = Constraint("陈述A", 0.9, 0.6, 0.9, cluster="c", is_root=False)
        b = Constraint("陈述B", 0.7, 0.6, 0.9, cluster="c", is_root=False)
        roots = self.ex.filter_and_cluster([a, b])
        self.assertEqual(len(roots), 1)
        self.assertEqual(roots[0].text, "陈述A")

    def test_is_question(self):
        self.assertTrue(self.ex._is_question("是否允许靠墙"))
        self.assertTrue(self.ex._is_question("请问怎么选"))
        self.assertTrue(self.ex._is_question("这样对吗？"))
        self.assertFalse(self.ex._is_question("四边都围"))

    def test_question_impact_floor(self):
        q = Constraint("是否允许靠墙", 0.2, 1.0, 0.9, cluster="c")
        roots = self.ex.filter_and_cluster([q])
        self.assertEqual(len(roots), 1)
        self.assertAlmostEqual(roots[0].impact, 0.7)

    def test_ask_cap_two(self):
        qs = [Constraint("是否A", 0.8, 0.8, 0.9),
              Constraint("是否B", 0.7, 0.8, 0.9),
              Constraint("是否C", 0.6, 0.8, 0.9)]
        prompt = ConstraintPipeline.ask_prompt(qs)
        self.assertIn("是否A", prompt)
        self.assertIn("是否B", prompt)
        self.assertNotIn("是否C", prompt)

    def test_ask_wraps_statement(self):
        c = Constraint("四面围 vs 一面靠墙", 0.85, 0.5, 0.9)
        prompt = ConstraintPipeline.ask_prompt([c])
        self.assertIn("请确认", prompt)

    def test_rewrite_default_to_question(self):
        c = Constraint("矩形四边均使用篱笆，不考虑借用墙、河岸等现成边界",
                       0.85, 0.5, 0.9)
        prompt = ConstraintPipeline.ask_prompt([c])
        self.assertIn("是否允许借用墙", prompt)

    def test_ask_strips_counterfactual(self):
        c = Constraint("是否允许靠墙；若可靠墙，面积会变成33.33",
                       0.8, 0.8, 0.9)
        prompt = ConstraintPipeline.ask_prompt([c])
        self.assertIn("是否允许靠墙", prompt)
        self.assertNotIn("33.33", prompt)

    def test_ask_questions_before_statements(self):
        q = Constraint("是否允许靠墙", 0.85, 0.5, 0.9)
        s = Constraint("周长20米", 0.95, 0.6, 0.9)
        prompt = ConstraintPipeline.ask_prompt([s, q])
        self.assertIn("是否允许靠墙", prompt)
        self.assertLess(prompt.find("是否允许靠墙"),
                        prompt.find("周长20米"))

    def test_filter_roots(self):
        first = self.ex.extract(FENCE)
        missing = self.ex.find_missing(FENCE, first)
        roots = self.ex.filter_and_cluster(first + missing)
        self.assertEqual(len(roots), 1)
        self.assertIn("四面", roots[0].text)

    def test_low_impact_dropped(self):
        first = self.ex.extract(FENCE)
        missing = self.ex.find_missing(FENCE, first)
        roots = self.ex.filter_and_cluster(first + missing)
        self.assertFalse(any("施工损耗" in c.text for c in roots))

    def test_cluster_root_preferred(self):
        # 墙长分数更高，但同簇根是“四面 vs 靠墙”
        first = self.ex.extract(FENCE)
        missing = self.ex.find_missing(FENCE, first)
        roots = self.ex.filter_and_cluster(first + missing)
        self.assertIn("四面", roots[0].text)
        self.assertEqual(roots[0].is_root, True)

    def test_pipeline_ask(self):
        env = Environment(max_asks=1, lambda_h=0.1)
        eng = EVOCEngine(env, FixedSolver())
        eng.state.scores = [0.5]
        pipe = ConstraintPipeline(self.ex, eng)
        roots = pipe.prepare(FENCE)
        self.assertEqual(len(roots), 1)
        self.assertGreater(eng.evoc(Action("ask")), 0)

    def test_lambda_h_threshold(self):
        # 同一个根约束：λ_h 低 → 问；λ_h 高 → 不问
        low = EVOCEngine(Environment(max_asks=1, lambda_h=0.3), FixedSolver())
        low.state.scores = [0.5]
        ConstraintPipeline(self.ex, low).prepare(FENCE)
        self.assertGreater(low.evoc(Action("ask")), 0)

        high = EVOCEngine(Environment(max_asks=1, lambda_h=0.6), FixedSolver())
        high.state.scores = [0.5]
        ConstraintPipeline(self.ex, high).prepare(FENCE)
        self.assertLess(high.evoc(Action("ask")), 0)

    def test_pipeline_prompt(self):
        roots = [Constraint("四面围 vs 一面靠墙", 0.85, 0.525, 0.9)]
        prompt = ConstraintPipeline.ask_prompt(roots)
        self.assertIn("四面", prompt)

    def test_underspecified(self):
        self.assertTrue(looks_underspecified(FENCE))
        self.assertFalse(looks_underspecified("1+1=?"))
