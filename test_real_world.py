# -*- coding: utf-8 -*-
"""真实业务 demo 的回归测试：扫描器、本地规范 Verifier、知识自愈闭环。

这几个组件是 demo 的“真”部分（真文件、真扫描、真读盘），
一旦比特腐烂，demo 就会变成一场表演 —— 所以单独锁住。
"""
import os
import time
import unittest

import demo_real_world as demo
from brain.dualstore import KnowledgeDoc, KnowledgeStore
from brain.verify import KnowledgeRefresher


class TestScanner(unittest.TestCase):
    def setUp(self):
        self.findings = demo.scan(demo.TARGET)
        self.rules = [f["rule"] for f in self.findings]
        self.lines = [f["line"] for f in self.findings]

    def test_finds_the_real_vulnerabilities(self):
        self.assertEqual(len(self.findings), 6)
        self.assertIn("SQL 字符串拼接", self.rules)
        self.assertIn("eval 执行外部输入", self.rules)
        self.assertIn("pickle 反序列化不可信数据", self.rules)
        self.assertIn("shell=True 拼接命令", self.rules)
        self.assertIn("硬编码凭据", self.rules)
        self.assertIn("MD5 弱哈希", self.rules)

    def test_ignores_docstring_mentions(self):
        """文件开头的说明里也提到 eval / shell=True，不能被当成代码。"""
        self.assertNotIn(4, self.lines)
        self.assertTrue(all(f["line"] > 8 for f in self.findings))

    def test_severity_mapping(self):
        md5 = [f for f in self.findings if f["rule"] == "MD5 弱哈希"][0]
        sql = [f for f in self.findings if f["rule"] == "SQL 字符串拼接"][0]
        self.assertEqual(md5["severity"], "中危")
        self.assertEqual(sql["severity"], "高危")


class TestLocalStandardVerifier(unittest.TestCase):
    def test_reads_the_current_standard(self):
        v = demo.LocalStandardVerifier(demo.STD_DIR, delay=0)
        r = v.verify("按现行应用安全规范判定等级", "standards/x.md#chunk_01")
        self.assertTrue(r.is_updated)
        self.assertIn("2024-11", r.new_content)
        self.assertTrue(r.new_ref.endswith("security_standard.md"))
        self.assertAlmostEqual(r.cost, 0.05)

    def test_missing_dir_returns_not_updated(self):
        v = demo.LocalStandardVerifier(os.path.join(demo.DEMO, "nope"), delay=0)
        self.assertFalse(v.verify("x", "y").is_updated)


class TestSelfHealing(unittest.TestCase):
    def test_expired_standard_is_replaced(self):
        k = KnowledgeStore()
        demo.seed_expired_standard(k)
        old = k.candidates()
        self.assertEqual(old, [], "种子数据应该是过期的")

        verifier = KnowledgeRefresher(
            demo.LocalStandardVerifier(demo.STD_DIR, delay=0), k)
        doc = k.documents()[0]
        result = verifier.verify("按现行应用安全规范判定等级", doc.ref)
        self.assertTrue(result.is_updated)

        docs = k.documents()
        self.assertEqual(len(docs), 2)
        v1 = [d for d in docs if d.version == "v1"][0]
        v2 = [d for d in docs if d.version == "v2"][0]
        self.assertFalse(v1.is_effective())
        self.assertTrue(v2.is_effective())
        self.assertIn("2024-11", v2.text)
        self.assertNotIn("2021", v2.text.splitlines()[1])
        self.assertEqual(len(k.candidates()), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
