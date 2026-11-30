# -*- coding: utf-8 -*-
"""外置大脑本地 HTTP 服务。

运行：
    python -m brain.server --db brain.db --port 8765 --lambda-h 0.4

接口：
    GET  /health
    GET  /search?q=...&k=5
    POST /remember   {"kind":"fact"|"rule","text":"...","source":"...","confidence":0.8}
    POST /think      {"task":"..."}
"""
from __future__ import annotations

import argparse
import hashlib
import json
import uuid
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from constraint_extractor import ConstraintExtractor
from evoc_engine import Environment

from .canary import Canary
from .core import ExternalBrain
from .llm import DeepSeekLLM
from .policy_store import PolicyStore


class BrainHandler(BaseHTTPRequestHandler):
    brain: ExternalBrain = None
    llm = None
    canary: Canary | None = None

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def _final_answer(self, task: str, feedback: list[dict]) -> str:
        choices = "; ".join(str(f["choice"]) for f in feedback)
        if self.llm is not None:
            try:
                return self.llm.complete(
                    "任务：%s\n用户已确认：%s\n请给出简洁最终答案。"
                    % (task, choices))
            except Exception as e:
                return "已记录选择，但生成答案失败：%s" % e
        return "已记录你的选择：%s" % choices

    def do_GET(self) -> None:
        u = urlparse(self.path)
        if u.path == "/health":
            self._send(200, {
                "ok": True,
                "facts": len(self.brain.store.all_facts()),
                "rules": len(self.brain.store.all_rules()),
                "episodes": len(self.brain.store.all_episodes()),
            })
        elif u.path == "/search":
            q = parse_qs(u.query).get("q", [""])[0]
            k = int(parse_qs(u.query).get("k", ["5"])[0])
            self._send(200, {"hits": self.brain.memory.search(q, k)})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:
        u = urlparse(self.path)
        try:
            body = self._body()
        except Exception as e:
            self._send(400, {"error": "bad json: %s" % e})
            return

        if u.path == "/remember":
            kind = body.get("kind", "fact")
            text = body.get("text", "")
            if not text:
                self._send(400, {"error": "text required"})
                return
            source = body.get("source", "observed")
            conf = float(body.get("confidence", 0.5))
            if kind == "rule":
                i = self.brain.remember_rule(text, source=source, confidence=conf)
            else:
                i = self.brain.remember_fact(text, source=source, confidence=conf)
            self._send(200, {"id": i, "kind": kind})
        elif u.path == "/think":
            task = body.get("task", "")
            if not task:
                self._send(400, {"error": "task required"})
                return
            task_id = body.get("task_id") or uuid.uuid4().hex
            feedback = self.brain.store.feedback_for(task_id)
            if feedback:
                arm = ""
                if self.canary is not None:
                    row = self.canary.task_for(task_id)
                    arm = row["arm"] if row else arm
                    self.canary.finish(task_id, 1.0)
                trace_id = self.brain.store.add_trace(
                    task, task_id=task_id, arm=arm, kind="answer",
                    gate="feedback", outcome="answer")
                payload = {
                    "kind": "answer",
                    "text": self._final_answer(task, feedback),
                    "task_id": task_id,
                    "trace_id": trace_id,
                    "choices": [],
                    "roots": [],
                    "evidence": [],
                    "cost": 0.0,
                }
                if self.canary is not None:
                    payload["canary"] = {
                        "arm": arm,
                        "status": self.canary.evaluate(),
                        "version": self.canary.candidate_version,
                    }
                self._send(200, payload)
                return
            arm = "active"
            policy = None
            if self.canary is not None:
                arm = self.canary.begin(task_id)
                policy = self.canary.policy_for(arm)
            out = self.brain.think(task, action_priors=policy,
                                   task_id=task_id)
            payload = asdict(out)
            payload["task_id"] = task_id
            if self.canary is not None:
                if out.kind == "answer":
                    self.canary.finish(task_id, 1.0)
                else:
                    self.canary.ask(task_id)
                payload["canary"] = {
                    "arm": arm,
                    "status": self.canary.evaluate(),
                    "version": self.canary.candidate_version,
                }
            for ch in payload.get("choices", []):
                q = ch.get("question", "")
                ch["constraint_id"] = hashlib.sha1(
                    q.encode("utf-8")).hexdigest()[:12]
            self._send(200, payload)
        elif u.path == "/feedback":
            task_id = body.get("task_id")
            kind = body.get("kind") or (
                "unknown_value" if body.get("unknown_key") else "choice")
            cid = body.get("constraint_id") or "rating"
            choice = body.get("choice") or ""
            score = body.get("score")
            if body.get("accepted") is not None:
                score = 1.0 if body["accepted"] else 0.0
            if kind == "unknown_value":
                key = body.get("unknown_key") or ""
                value = body.get("value")
                if not task_id or not key or value is None or str(value) == "":
                    self._send(400, {
                        "error": "task_id, unknown_key and value required"})
                    return
                self.brain.store.set_task_unknown(
                    task_id, key, str(value), "user",
                    self.brain.store.task_round(task_id))
                self.brain.store.add_feedback(task_id, key, str(value), body)
                self._send(200, {"ok": True, "task_id": task_id,
                                 "kind": "unknown_value",
                                 "unknown_key": key})
                return
            if kind != "choice":
                self._send(400, {"error": "unknown feedback kind"})
                return
            if not task_id or (not choice and score is None):
                self._send(400, {
                    "error": "task_id and choice/score required"})
                return
            if score is not None:
                score = max(0.0, min(1.0, float(score)))
            self.brain.store.add_feedback(task_id, cid, str(choice), body)
            payload = {"ok": True, "task_id": task_id}
            if score is not None and self.canary is not None:
                self.canary.user_score(task_id, score)
                payload["canary"] = {
                    "status": self.canary.evaluate(),
                    "version": self.canary.candidate_version,
                }
            self._send(200, payload)
        else:
            self._send(404, {"error": "not found"})

    def log_message(self, fmt, *args):
        pass


def make_server(db_path: str = ":memory:", host: str = "127.0.0.1",
                port: int = 8765, lambda_h: float = 0.4,
                samples: int = 1, extractor=None, llm=None,
                canary_version: int | None = None,
                canary_fraction: float = 0.1,
                canary_min_samples: int = 40,
                canary_abandon_after: float = 1800.0):
    brain = ExternalBrain(
        db_path,
        env=Environment(max_asks=1, lambda_h=lambda_h, max_samples=2),
        extract_samples=samples,
        extractor=extractor,
    )
    if llm is not None and hasattr(llm, "set_meta"):
        llm.set_meta(brain.meta)
    canary = None
    if canary_version is not None:
        canary = Canary(
            brain.store, PolicyStore(brain.store), "evoc_priors",
            canary_version, fraction=canary_fraction,
            min_samples=canary_min_samples,
            abandon_after=canary_abandon_after)
        brain.canary = canary
    handler = type("BoundBrainHandler", (BrainHandler,),
                   {"brain": brain, "llm": llm, "canary": canary})
    httpd = ThreadingHTTPServer((host, port), handler)
    return httpd, brain


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="brain.db")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--lambda-h", type=float, default=0.4)
    p.add_argument("--samples", type=int, default=1)
    p.add_argument("--real", action="store_true",
                   help="用 DeepSeek 做约束抽取（需 DEEPSEEK_API_KEY）")
    p.add_argument("--canary-version", type=int, default=None,
                   help="启用 Canary 的候选 policy 版本")
    p.add_argument("--canary-fraction", type=float, default=0.1)
    p.add_argument("--canary-min-samples", type=int, default=40)
    p.add_argument("--canary-abandon-after", type=float, default=1800.0,
                   help="ask 后多少秒无回应判 abandoned")
    args = p.parse_args()

    extractor = None
    llm = None
    if args.real:
        llm = DeepSeekLLM()
        extractor = ConstraintExtractor(llm=llm, trigger="v2")
    httpd, brain = make_server(
        args.db, args.host, args.port, args.lambda_h, args.samples,
        extractor, llm, args.canary_version, args.canary_fraction,
        args.canary_min_samples, args.canary_abandon_after)
    print("brain service: http://%s:%d  db=%s" % (args.host, args.port, args.db))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        brain.close()


if __name__ == "__main__":
    main()
