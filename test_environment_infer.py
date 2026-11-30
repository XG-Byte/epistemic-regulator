# -*- coding: utf-8 -*-
"""环境推断的单元测试。"""
import unittest

from environment_infer import infer_environment


class TestEnvironmentInfer(unittest.TestCase):
    def test_student(self):
        r = infer_environment("老师布置的作业，帮我解这道题，要写过程")
        self.assertEqual(r.env.role, "student")
        self.assertEqual(r.env.purpose, "learn")
        self.assertEqual(r.env.output, "process")

    def test_decision(self):
        r = infer_environment("我们要不要上线这个功能，风险多大")
        self.assertEqual(r.env.role, "decision-maker")
        self.assertEqual(r.env.output, "branch")
        self.assertEqual(r.env.stakes, "high")
        self.assertEqual(r.env.ambiguity, "must")

    def test_engineer(self):
        r = infer_environment("帮我实现这个接口，部署到测试环境")
        self.assertEqual(r.env.role, "engineer")
        self.assertEqual(r.env.output, "single")
        self.assertEqual(r.env.stakes, "medium")

    def test_urgent(self):
        r = infer_environment("很急，今天截止")
        self.assertEqual(r.env.time, "urgent")
        self.assertGreaterEqual(r.env.lambda_h, 5.0)

    def test_casual(self):
        r = infer_environment("随便聊聊，推荐个电影")
        self.assertEqual(r.env.role, "casual")
        self.assertEqual(r.env.lambda_h, 0.5)

    def test_needs_confirmation(self):
        r = infer_environment("上线")
        self.assertTrue(r.needs_confirmation)
        self.assertLess(r.confidence, 0.5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
