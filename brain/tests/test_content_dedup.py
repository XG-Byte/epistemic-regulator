# -*- coding: utf-8 -*-
"""内容去重：挡「内容相同、doc_id 不同」的副本。

为什么需要它：自动填充最大的敌人是同一份内容反复入库（换 URL、加参数、抓两次）。
`DuplicateDocument` 只按 (doc_id, section, version, claim) 查重，挡不住换名字再灌一遍。

归一化只抹**空白差异**（折叠连续空白 + 去首尾），不抹词间空格 ——
「同一份内容」和「同一份 内容」是两个不同的串，这是有意的。
"""
import time
import unittest

from brain.dualstore import (DuplicateContent, DuplicateDocument, KnowledgeDoc,
                             KnowledgeStore, content_hash)


def doc(doc_id="a.md", text="同一份内容", **kw):
    return KnowledgeDoc(doc_id=doc_id, section="s1", text=text, **kw)


class TestHash(unittest.TestCase):
    def test_stable_and_short(self):
        h = content_hash("同一份内容")
        self.assertEqual(len(h), 16)
        self.assertEqual(h, content_hash("同一份内容"))

    def test_whitespace_insensitive(self):
        self.assertEqual(content_hash("abc  def\n"), content_hash("abc def"))
        self.assertEqual(content_hash("  x  "), content_hash("x"))

    def test_word_spacing_is_meaningful(self):
        self.assertNotEqual(content_hash("同一份内容"), content_hash("同一份 内容"))

    def test_different_text(self):
        self.assertNotEqual(content_hash("甲"), content_hash("乙"))


class TestDedup(unittest.TestCase):
    def setUp(self):
        self.k = KnowledgeStore()
        self.k.ingest(doc())

    def tearDown(self):
        self.k.close()

    def test_same_content_other_doc_id_blocked(self):
        with self.assertRaises(DuplicateContent) as cm:
            self.k.ingest(doc(doc_id="b.md"))
        self.assertEqual(cm.exception.existing_ref, "a.md#s1")
        self.assertEqual(len(self.k), 1)

    def test_whitespace_variant_blocked(self):
        with self.assertRaises(DuplicateContent):
            self.k.ingest(doc(doc_id="b.md", text="  同一份内容\n"))

    def test_different_content_allowed(self):
        self.k.ingest(doc(doc_id="b.md", text="另一份内容"))
        self.assertEqual(len(self.k), 2)

    def test_opt_in_duplicate(self):
        self.k.ingest(doc(doc_id="b.md"), allow_duplicate_content=True)
        self.assertEqual(len(self.k), 2)

    def test_same_doc_id_still_raises_duplicate_document(self):
        with self.assertRaises(DuplicateDocument):
            self.k.ingest(doc())

    def test_expired_duplicate_does_not_block(self):
        k = KnowledgeStore()
        k.ingest(doc(doc_id="old.md",
                     effective_to=time.time() - 86400))
        k.ingest(doc(doc_id="new.md"))          # 旧的那条已失效，不算重复
        self.assertEqual(len(k), 2)
        k.close()

    def test_find_by_content_ignores_expired(self):
        k = KnowledgeStore()
        k.ingest(doc(doc_id="old.md",
                     effective_to=time.time() - 86400))
        self.assertIsNone(k.find_by_content(content_hash("同一份内容")))
        k.ingest(doc(doc_id="new.md"))
        self.assertEqual(k.find_by_content(content_hash("同一份内容")).doc_id,
                         "new.md")
        k.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
