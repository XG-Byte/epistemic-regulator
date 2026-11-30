# -*- coding: utf-8 -*-
"""认知图骨架的单元测试。"""
import time
import unittest

from cognitive_graph import CognitiveGraph


class TestCognitiveGraph(unittest.TestCase):
    def setUp(self):
        self.g = CognitiveGraph()
        self.task = self.g.add_node("task", "围菜地")
        self.assume = self.g.add_node("assumption", "四面都围", meta={"p_fail": 0.5})
        self.cand = self.g.add_node("candidate", "25 平方米", meta={"score": 0.8})
        self.g.add_edge(self.task, self.assume, "about")
        self.g.add_edge(self.assume, self.cand, "derived_from")

    def test_add_node(self):
        self.assertEqual(self.g.nodes[self.task].kind, "task")
        self.assertEqual(self.g.nodes[self.assume].text, "四面都围")

    def test_neighbors(self):
        ns = {n.id for n in self.g.neighbors(self.assume)}
        self.assertEqual(ns, {self.task, self.cand})

    def test_neighbors_kind(self):
        ns = {n.id for n in self.g.neighbors(self.assume, kind="about")}
        self.assertEqual(ns, {self.task})

    def test_subgraph_depth1(self):
        nodes, edges = self.g.subgraph(self.task, depth=1)
        self.assertEqual(set(nodes), {self.task, self.assume})
        self.assertEqual(len(edges), 1)

    def test_subgraph_depth2(self):
        nodes, edges = self.g.subgraph(self.task, depth=2)
        self.assertEqual(set(nodes), {self.task, self.assume, self.cand})
        self.assertEqual(len(edges), 2)

    def test_update_meta(self):
        self.g.update(self.assume, p_fail=0.7)
        self.assertEqual(self.g.nodes[self.assume].meta["p_fail"], 0.7)

    def test_find_by_kind(self):
        ids = {n.id for n in self.g.find_by_kind("candidate")}
        self.assertEqual(ids, {self.cand})

    def test_query(self):
        ids = {n.id for n in self.g.query("四面")}
        self.assertEqual(ids, {self.assume})

    def test_decay(self):
        tmp = self.g.add_node("memory", "临时", ttl=0.0)
        self.g.add_edge(self.task, tmp, "about")
        dead = self.g.decay(now=time.time() + 1)
        self.assertIn(tmp, dead)
        self.assertNotIn(tmp, self.g.nodes)
        self.assertFalse(any(e.src == tmp or e.dst == tmp for e in self.g.edges))


if __name__ == "__main__":
    unittest.main(verbosity=2)
