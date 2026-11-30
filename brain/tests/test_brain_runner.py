# -*- coding: utf-8 -*-
"""ExternalBrain runner / canary scorer 测试。"""
import unittest

from brain.brain_runner import (BrainCanaryScorer, BrainEvalRunner,
                                make_brain_runner)
from brain.core import CannedAnswerer, ExternalBrain
from brain.store import Store
from evoc_engine import Environment


def make_brain(answer="25 平方米"):
    return ExternalBrain(
        env=Environment(max_asks=0, lambda_h=10, max_samples=2),
        answerer=CannedAnswerer(answer),
    )


class TestBrainRunner(unittest.TestCase):
    def test_runner_scores_and_applies_policy(self):
        brain = make_brain()
        runner = BrainEvalRunner(brain)
        out = runner({"task": "围菜地", "expected": "25 平方米"},
                     {"tool": 0.1})
        self.assertEqual(out["score"], 1.0)
        self.assertNotIn("tool", brain.env.action_priors)
        brain.close()

    def test_contains_score(self):
        brain = make_brain("答案是 25 平方米")
        runner = BrainEvalRunner(brain)
        out = runner({"task": "围菜地", "expected": "25"}, {})
        self.assertEqual(out["score"], 0.8)
        brain.close()

    def test_canary_scorer(self):
        store = Store(":memory:")
        store.add_eval_task("t1", "围菜地", "25 平方米")
        brain = make_brain()
        scorer = BrainCanaryScorer(store, BrainEvalRunner(brain))
        out = scorer("t1", {})
        self.assertEqual(out["score"], 1.0)
        brain.close()
        store.close()

    def test_make_brain_runner(self):
        runner = make_brain_runner()
        self.assertIsInstance(runner, BrainEvalRunner)
        runner.brain.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
