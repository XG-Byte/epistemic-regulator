# -*- coding: utf-8 -*-
"""双库隔离测试：出处强制 / 只读契约 / 版本链 / 迁移分流。"""
import unittest

from brain.dualstore import (DuplicateDocument, KnowledgeDoc, KnowledgeStore,
                             MemoryRecord, MemoryStore, ProvenanceError,
                             ReadOnlyViolation, VersionConflict,
                             migrate_from_store)


def doc(text="退款政策：7 天无理由", doc_id="D-1", section="§4.2",
        version="v1", authority=4, answers=(), **kw):
    return KnowledgeDoc(doc_id=doc_id, section=section, text=text,
                        version=version, authority=authority,
                        answers=tuple(answers), **kw)


def rec(key="refund", content="7 天无理由", source="user:chat",
        kind="semantic", confidence=0.8, **kw):
    return MemoryRecord(key=key, content=content, source=source,
                        kind=kind, confidence=confidence, **kw)


class TestKnowledgeStore(unittest.TestCase):
    def setUp(self):
        self.store = KnowledgeStore()

    def test_doc_id_required(self):
        with self.assertRaises(ProvenanceError):
            KnowledgeDoc(doc_id="", section="§1", text="x")

    def test_section_required(self):
        with self.assertRaises(ProvenanceError):
            KnowledgeDoc(doc_id="D-1", section="  ", text="x")

    def test_authority_range(self):
        with self.assertRaises(ValueError):
            doc(authority=9)

    def test_duplicate_ingest_rejected(self):
        self.store.ingest(doc())
        with self.assertRaises(DuplicateDocument):
            self.store.ingest(doc())

    def test_same_doc_different_version_allowed(self):
        self.store.ingest(doc(version="v1", text="旧说法"))
        self.store.ingest(doc(version="v2", text="新说法"))
        self.assertEqual(len(self.store), 2)

    def test_read_only_contract(self):
        self.store.ingest(doc())
        with self.assertRaises(ReadOnlyViolation):
            self.store.update()
        with self.assertRaises(ReadOnlyViolation):
            self.store.delete()
        self.assertEqual(len(self.store), 1)

    def test_effectivity_window(self):
        self.store.ingest(doc(effective_to=1.0))      # 1970 年就过期
        self.store.ingest(doc(doc_id="D-2", section="§1"))
        live = self.store.candidates()
        self.assertEqual(len(live), 1)
        self.assertEqual(live[0].doc_id, "D-2")


class TestMemoryStore(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()

    def test_source_required(self):
        with self.assertRaises(ProvenanceError):
            rec(source="   ")

    def test_kind_validated(self):
        with self.assertRaises(ValueError):
            rec(kind="rumor")

    def test_version_chain(self):
        v1 = self.store.write(rec())
        self.assertEqual(v1.version, 1)
        with self.assertRaises(VersionConflict):
            self.store.write(rec(content="改成 15 天"))   # 没带 supersedes
        v2 = self.store.write(rec(content="改成 15 天", supersedes=1))
        self.assertEqual(v2.version, 2)
        self.assertEqual([r.version for r in self.store.history("refund")],
                         [1, 2])

    def test_identical_write_is_idempotent(self):
        self.store.write(rec())
        again = self.store.write(rec(supersedes=1))
        self.assertEqual(again.version, 1)
        self.assertEqual(len(self.store.history("refund")), 1)

    def test_episodes_are_append_only(self):
        a = self.store.append_episode("t1", "第一次尝试", "runtime")
        b = self.store.append_episode("t1", "第二次尝试", "runtime")
        self.assertNotEqual(a, b)
        self.assertEqual(len(self.store.episodes()), 2)

    def test_valid_to_filters_candidates(self):
        self.store.write(rec(valid_to=1.0))
        self.assertEqual(self.store.candidates(), [])


class TestPhysicalIsolation(unittest.TestCase):
    def test_two_stores_do_not_share_rows(self):
        k = KnowledgeStore()
        m = MemoryStore()
        k.ingest(doc())
        self.assertEqual(len(k), 1)
        self.assertEqual(len(m), 0)
        self.assertEqual(m.candidates(), [])
        m.write(rec())
        self.assertEqual(len(k), 1)          # 互不影响


class _FakeLegacyStore:
    """最简旧库替身：只提供迁移用到的三个方法。"""

    def __init__(self, facts, rules, episodes):
        self._facts, self._rules, self._episodes = facts, rules, episodes

    def all_facts(self):
        return self._facts

    def all_rules(self):
        return self._rules

    def all_episodes(self):
        return self._episodes


class TestMigration(unittest.TestCase):
    def test_facts_and_rules_go_to_memory_not_knowledge(self):
        legacy = _FakeLegacyStore(
            facts=[{"id": "f1", "text": "用户每月开支 6000", "source": "user",
                    "confidence": 0.9}],
            rules=[{"id": "r1", "text": "不碰杠杆", "source": "declared",
                    "confidence": 0.8}],
            episodes=[{"task": "理财", "summary": "给了方案"}])
        knowledge = KnowledgeStore()
        memory = MemoryStore()
        stats = migrate_from_store(legacy, knowledge, memory)
        self.assertEqual(stats["facts"], 1)
        self.assertEqual(stats["rules"], 1)
        self.assertEqual(stats["episodes"], 1)
        self.assertEqual(len(knowledge), 0)     # 旧库没有 doc_id，进不了知识库
        self.assertEqual(len(memory), 2)
        self.assertEqual(memory.get("f1").kind, "semantic")
        self.assertEqual(memory.get("r1").kind, "procedural")

    def test_record_without_source_is_skipped(self):
        legacy = _FakeLegacyStore(
            facts=[{"id": "f2", "text": "无出处的说法", "source": "",
                    "confidence": 0.5}],
            rules=[], episodes=[])
        memory = MemoryStore()
        stats = migrate_from_store(legacy, KnowledgeStore(), memory)
        self.assertEqual(stats["skipped"], 1)
        self.assertEqual(len(memory), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
