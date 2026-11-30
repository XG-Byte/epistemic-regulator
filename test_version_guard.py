# -*- coding: utf-8 -*-
"""版本裁决与回滚防护。

核心命题：知识库的「新旧」只能由**文档自己声明的版本**决定。
看文件 mtime 的话，谁摸一下旧文件，知识库就被静默退回旧版。
"""
import time
import unittest

from brain.contracts import VerificationResult
from brain.dualstore import KnowledgeDoc, KnowledgeStore
from brain.versions import compare_versions, describe, extract_version
from brain.verify import KnowledgeRefresher


class _External:
    """可编程的外部源：返回固定版本与正文。"""

    def __init__(self, version, content="新内容", updated=True,
                 cost=0.05):
        self.version = version
        self.content = content
        self.updated = updated
        self.cost = cost

    def verify(self, need, ref):
        return VerificationResult(self.updated, self.content, ref,
                                  self.cost, "test", version=self.version)


class TestVersions(unittest.TestCase):
    def test_compare(self):
        cases = [
            ("2024-11", "2021", 1),
            ("2021", "2024-11", -1),
            ("v2", "v1", 1),
            ("1.10", "1.9", 1),
            ("2024-11", "2024-11", 0),
            ("2", "10", -1),
        ]
        for a, b, want in cases:
            self.assertEqual(compare_versions(a, b), want, "%s vs %s" % (a, b))

    def test_missing_version_is_lowest(self):
        self.assertEqual(compare_versions("2021", ""), 1)
        self.assertEqual(compare_versions("", ""), 0)

    def test_extract(self):
        self.assertEqual(extract_version("版本：2024-11（替代 2021 版）"),
                         "2024-11")
        self.assertEqual(extract_version("## 规范\nVersion: 3.2"), "3.2")
        self.assertEqual(extract_version("没有版本号"), "")

    def test_describe(self):
        self.assertEqual(describe("2024-11", "2021"), "2024-11 > 2021")


class TestRollbackGuard(unittest.TestCase):
    def _store(self, version="2021", text="旧规范", expired=True):
        k = KnowledgeStore()
        k.ingest(KnowledgeDoc(
            doc_id="sop/a.md", section="chunk_01", text=text,
            version="v1", doc_version=version,
            effective_to=(time.time() - 86400) if expired else None))
        return k

    def test_older_source_is_refused(self):
        k = self._store("2024-11")
        v = KnowledgeRefresher(_External("2021"), k)
        r = v.verify("规范", "sop/a.md#chunk_01")
        self.assertFalse(r.is_updated)
        self.assertIn("拒绝回滚", r.note)
        self.assertEqual(len(k.documents()), 1, "库内不应新增版本")
        self.assertEqual(v.last_verdict, "refuse")

    def test_same_version_is_refused(self):
        k = self._store("2024-11")
        v = KnowledgeRefresher(_External("2024-11"), k)
        r = v.verify("规范", "sop/a.md#chunk_01")
        self.assertFalse(r.is_updated)
        self.assertIn("一致", r.note)
        self.assertEqual(len(k.documents()), 1)

    def test_missing_version_cannot_overwrite_versioned_doc(self):
        k = self._store("2024-11")
        v = KnowledgeRefresher(_External(""), k)
        r = v.verify("规范", "sop/a.md#chunk_01")
        self.assertFalse(r.is_updated)
        self.assertIn("未声明版本", r.note)

    def test_newer_source_is_accepted(self):
        k = self._store("2021")
        v = KnowledgeRefresher(_External("2024-11", "新规范正文"), k)
        r = v.verify("规范", "sop/a.md#chunk_01")
        self.assertTrue(r.is_updated)
        self.assertEqual(r.version, "2024-11")
        docs = k.documents()
        self.assertEqual(len(docs), 2)
        newest = [d for d in docs if d.version == "v2"][0]
        self.assertEqual(newest.doc_version, "2024-11")
        self.assertEqual(newest.text, "新规范正文")
        self.assertTrue(newest.is_effective())

    def test_versionless_doc_can_be_upgraded(self):
        k = self._store("")
        v = KnowledgeRefresher(_External("2024-11"), k)
        self.assertTrue(v.verify("规范", "sop/a.md#chunk_01").is_updated)

    def test_external_failure_is_passthrough(self):
        k = self._store("2021")
        v = KnowledgeRefresher(_External("2024-11", updated=False), k)
        r = v.verify("规范", "sop/a.md#chunk_01")
        self.assertFalse(r.is_updated)
        self.assertEqual(v.last_verdict, "none")
        self.assertEqual(len(k.documents()), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
