# -*- coding: utf-8 -*-
"""缺口占比定价：把 `_dominant()` 的标量化在决策入口处展开。

动机（有实验支撑，见 eval/README.md §7）：5 个 MISSING + 1 个 EXPIRED 的任务，
旧实现按主导类型 EXPIRED 定价，`_ask_bias("expired")` = -0.15，于是"问人"被扣分，
哪怕缺失有 5 个 —— 这就是把「缺口是类型」又压回了单一标签。
"""
import unittest

from brain.coverage import GapKind
from evoc_engine import (EVOCEngine, Environment, _ask_bias, _reason_bias,
                         _share)


def mix(**kw):
    return dict(kw)


class TestShare(unittest.TestCase):
    def test_share(self):
        m = {"a": "missing", "b": "missing", "c": "expired"}
        self.assertAlmostEqual(_share(m, "missing"), 2 / 3)
        self.assertAlmostEqual(_share(m, "expired"), 1 / 3)
        self.assertEqual(_share(m, "filtered"), 0.0)

    def test_share_without_mix_returns_none(self):
        self.assertIsNone(_share(None, "missing"))
        self.assertIsNone(_share({}, "missing"))


class TestAskBias(unittest.TestCase):
    def test_old_behaviour_without_mix(self):
        """没有 per-need 信息时保持旧行为：主导是 expired 就扣分。"""
        self.assertAlmostEqual(_ask_bias("expired"), -0.15)
        self.assertAlmostEqual(_ask_bias("missing"), 0.20)

    def test_mix_flips_the_sign(self):
        """5 缺失 + 1 过期：旧实现扣分，新实现应该加分。"""
        m = {"a": "missing", "b": "missing", "c": "missing",
             "d": "missing", "e": "missing", "f": "expired"}
        old = _ask_bias("expired")          # -0.15
        new = _ask_bias("expired", m)
        self.assertLess(old, 0)
        self.assertGreater(new, 0, "缺失占多数时，问人应该被鼓励")
        self.assertGreater(new, old)

    def test_all_expired_still_penalised(self):
        """全是过期时仍然不该打扰用户。"""
        m = {"a": "expired", "b": "expired"}
        self.assertLess(_ask_bias("expired", m), 0)


class TestReasonBias(unittest.TestCase):
    def test_reason_scales_with_filtered_share(self):
        m = {"a": "filtered", "b": "missing", "c": "missing", "d": "missing"}
        self.assertAlmostEqual(_reason_bias("filtered", m), 0.10 * 0.25)
        self.assertAlmostEqual(_reason_bias("filtered"), 0.10)


class TestStateWiring(unittest.TestCase):
    def _engine(self):
        class _Cov:
            diagnosis = GapKind.EXPIRED
            gap = ("a", "b")
            severity = 1.0
            is_complete = False
            is_empty = False

        eng = EVOCEngine(Environment(), solver=None)
        eng.set_coverage(_Cov(), {"a": "missing", "b": "expired"})
        return eng

    def test_set_coverage_stores_mix(self):
        eng = self._engine()
        self.assertEqual(eng.state.gap_kinds, {"a": "missing", "b": "expired"})

    def test_default_is_empty_dict(self):
        eng = EVOCEngine(Environment(), solver=None)
        self.assertEqual(eng.state.gap_kinds, {})
        eng.set_coverage(None)
        self.assertEqual(eng.state.gap_kinds, {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
