# -*- coding: utf-8 -*-
"""URL 检查器与组合检查器的测试。"""
import unittest

from evoc_engine import VerifyResult
from verifiers import CompositeVerifier, UrlVerifier


class TestUrlVerifier(unittest.TestCase):
    def test_ok(self):
        v = UrlVerifier(fetcher=lambda url: (200, "image/png"))
        r = v.verify("https://example.com/a.png")
        self.assertTrue(r.allowed)
        self.assertEqual(r.penalty, 0.0)
        self.assertTrue(r.ok)

    def test_404(self):
        v = UrlVerifier(fetcher=lambda url: (404, ""))
        r = v.verify("https://example.com/missing.png")
        self.assertFalse(r.allowed)
        self.assertAlmostEqual(r.penalty, 0.5)

    def test_wrong_content_type(self):
        v = UrlVerifier(fetcher=lambda url: (200, "text/html"))
        r = v.verify("https://example.com/page")
        self.assertFalse(r.allowed)
        self.assertAlmostEqual(r.penalty, 0.3)

    def test_exception(self):
        def boom(url):
            raise TimeoutError("timeout")
        v = UrlVerifier(fetcher=boom)
        r = v.verify("https://example.com/a.png")
        self.assertTrue(r.allowed)   # 检查失败不误判
        self.assertFalse(r.ok)
        self.assertIn("error", r.evidence)

    def test_bad_scheme(self):
        v = UrlVerifier(fetcher=lambda url: (200, "image/png"))
        r = v.verify("ftp://example.com/a.png")
        self.assertFalse(r.allowed)


class CountingVerifier:
    def __init__(self, result):
        self.result = result
        self.calls = 0

    def verify(self, answer):
        self.calls += 1
        return self.result


class TestComposite(unittest.TestCase):
    def test_short_circuit(self):
        first = CountingVerifier(VerifyResult(False, 0.5, "bad", True))
        second = CountingVerifier(VerifyResult(True, 0.0, "ok", True))
        c = CompositeVerifier([first, second])
        r = c.verify("x")
        self.assertFalse(r.allowed)
        self.assertEqual(first.calls, 1)
        self.assertEqual(second.calls, 0)

    def test_all_pass(self):
        a = CountingVerifier(VerifyResult(True, 0.0, "a", True))
        b = CountingVerifier(VerifyResult(True, 0.0, "b", True))
        c = CompositeVerifier([a, b])
        r = c.verify("x")
        self.assertTrue(r.allowed)
        self.assertEqual(a.calls, 1)
        self.assertEqual(b.calls, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
