# Epistemic Regulator <sub>v1.0.0</sub>

**English** | [中文](README.md)

[![secret scan](https://github.com/XG-Byte/epistemic-regulator/actions/workflows/secrets.yml/badge.svg)](https://github.com/XG-Byte/epistemic-regulator/actions/workflows/secrets.yml)
[![Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

> **A local cognitive-control kernel that does not depend on any particular LLM.**
>
> The model is just an executor it schedules: swap DeepSeek for a local model — or for a
> template function — and the kernel's retrieval, diagnosis, costing, verification and
> write logic does not change by a single line.

| Layer | Name | Answers |
|---|---|---|
| Mechanism | **Epistemic Regulator** | What to do next, given a belief that has a gap |
| Storage | **Dual Store** | What may enter the memory/knowledge base, and when it expires |

In one sentence: **a belief regulator that takes "what is missing" as its control signal,
"what can be proven" as its write gate, and "how long it stays true" as its expiry.**
It does not store beliefs — it keeps the account of *why* each belief is allowed.

> Full mechanism: [ARCHITECTURE_FULL.md §0](ARCHITECTURE_FULL.md#0-这是什么命名与机制总述)
> (Chinese). That chapter is self-contained — you do not need the rest of the document.

`362 tests passed` · `python 3.12` · `zero third-party dependencies` (`rich` only in an
optional demo client, with a fallback path)

---

## The 30-second version

A question comes in. The kernel does four things:

1. **Retrieve** — query two physically separate stores (external knowledge keyed by
   mandatory `doc_id`; internal memory keyed by mandatory `source`);
2. **Diagnose** — split "what is missing" into `MISSING / EXPIRED / FILTERED` instead of
   throwing back a single `coverage=0.4`;
3. **Cost it out** — price each action by gap type (ask a human / dig deeper / re-query /
   generate / stop), and never burn inference on a zero-hit;
4. **Self-heal** — if knowledge is stale, re-verify it at the source, let it through the
   version gate and the trust gate, write it back, then answer again automatically.

A thin `AgentController` wraps this, collapsing "many atomic `think()` calls" into "one
conversation" — the user sees two progress lines and one final answer.

---

## Three figures

### ① Kernel: what happens inside one `think()`

![Kernel architecture](docs/figures/kernel.png)

Seven layers: input perception → metacognition (axioms + two gates) → dual-store storage →
coverage ledger → EVOC costing → five-action space → execution output, plus a
self-learning flywheel.

### ② Dual Store: knowledge and memory are physically isolated

![Dual store](docs/figures/dual-store.png)

One external knowledge store (read-only, mandatory `doc_id`, human-ingested) plus four
kinds of memory (working / semantic / procedural / episodic); two provenance contracts,
three channels — and the "ingest" channel deliberately has **no gate**, because what a
human ingests is authoritative material, and distilled output must never be able to
write into it.

### ③ Shell: one conversation, one answer

![Agent shell](docs/figures/shell.png)

Admission → loop → circuit breaker → degradation. The shell depends only on four contract
surfaces of the kernel; intermediate states go to the audit trail, never to the user.

---

## Tests

![362 tests passed](docs/figures/tests-green.png)

```bash
# 1) Facade layer (brain/)
python -m unittest discover -s brain/tests -t .        # 181

# 2) Engine layer (17 modules at the repo root)
python -m unittest test_evoc_engine test_retrieval test_constraint_extractor \
  test_retrieval_calibration test_cognitive_graph test_graph_integration \
  test_evoc_coverage test_diagnosis_routing test_tool_verify test_real_world \
  test_version_guard test_trust_gate test_verifiers test_verify_tools \
  test_boundary test_environment_infer test_graph_feedback   # 175

# 3) Scanner contract tests (the Python and PowerShell implementations must agree)
python -m unittest discover -s tests -t .              # 6
```

**362 passed / 0 failed / 0 skipped.**

> `trading/` (a BTCUSDT 1m strategy backtest, 75 tests) is a separate trading-research
> subproject containing concrete strategy parameters and derived exchange data. It is
> **not** part of this open-source repository.

---

## The safety chain: every link can refuse

```
retrieve → diagnose → re-verify → version adjudication → trust gate
```

- [x] **Retrieve** — `DualStoreRetriever` queries both stores and returns
      `CoverageResult(knowledge_hit, memory_hit, gap, diagnosis)`
- [x] **Diagnose** — gaps fall into three types: `MISSING` (not there),
      `EXPIRED` (there but stale), `FILTERED` (there but below the threshold)
- [x] **Re-verify** — the `tool` action calls a `Verifier`; `KnowledgeRefresher`
      deprecates the old version and ingests the new one
- [x] **Version adjudication** — the external version must be **strictly higher** than the
      stored one, otherwise the write is refused (`v1(2021)` will not be overwritten by `2021`)
- [x] **Trust gate** — a source allowlist plus a content signature (HMAC); an untrusted
      source cannot get in even if it claims to be "version 2099"

Every refusal path **writes nothing and never fakes success**. It returns
`is_updated=False` with a reason, and the shell ends up with `degraded=True`, telling the
user the truth.

Measured (`python demo_real_world.py`):

```
Rollback guard: pretend the upstream source only has the 2021 edition
   verdict : refused      reason : external version 2021 is lower than stored 2024-11

Poisoning guard
   untrusted source (claims 2099)   → refused: source "evil-hub" is not on the allowlist
   trusted name + forged signature  → refused: signature verification failed
```

---

## Quick start

Pure standard library — nothing to install (Python ≥ 3.10):

```bash
# Real-world demo: audit a genuinely vulnerable script and automatically
# upgrade an expired security standard to the current edition
python demo_real_world.py

# A single atomic turn (reproducible, auditable)
python -c "from brain.core import ExternalBrain; b = ExternalBrain(':memory:'); print(b.think('explain opportunity cost').text)"

# One conversation (swallows intermediate states, includes the circuit breaker)
python -c "from brain.agent_loop import AgentController; from brain.core import ExternalBrain; b = ExternalBrain(':memory:'); print(AgentController(b).chat('explain opportunity cost').text)"
```

With `DEEPSEEK_API_KEY` set, the report is written by a real LLM; without it, by a
deterministic template — **in both cases the standard's version comes from the knowledge
store**, never hard-coded.

---

## Plug in your own data

What this repo open-sources is the **mechanism and the process**, not the data. That is
not a shortcoming; it is the division of labour:

> **You almost certainly already have the data. What is hard is deciding whether it may
> be used, whether it still holds, and whether it is worth the cost of checking.**
> This repository handles the second part.

Both stores are already built — schema, provenance contracts, validity windows and write
gates are all in place. You only need to feed them:

| What you want to plug in | Entry point | What it does for you |
|---|---|---|
| Company docs / standards / wiki / manuals | `Ingestor(store, llm, knowledge=kb).ingest(doc_id, text)` | Splits into items anchored at `doc_id#chunk_NN`, each with a validity window and authority; when it goes stale, `tool` can re-verify it at the source |
| Structured facts / preferences / persona | `MemoryStore.write(MemoryRecord(...))` | Carries `source`, confidence and a validity interval; conflicts are resolved by authority, not by "last write wins" |
| Task history / run outcomes | `MemoryStore.append_episode(task, content, source)` | Append-only, never overwritten, replayable |
| Your own external systems (intranet wiki, Confluence, tickets, databases) | Implement `Verifier.verify(need, expired_ref) -> VerificationResult` | When knowledge expires, the kernel asks **the place you designate**; it writes back only if the version is higher and the source is trusted |

What you get immediately:

- **Gap typing** — not "no hit", but "absent / expired / filtered", each with its own action;
- **Automatic repair** — stale knowledge is re-verified at the source and passes the
  version and trust gates before being written back; rollbacks and poisoning are refused;
- **Degrade instead of fabricate** — if it cannot be verified, it says so, instead of
  inventing a complete-looking answer;
- **Cost is computable** — whether to check, and whether to ask a human, is priced by
  EVOC; it can conclude "this is not worth the money".

`ExternalBrain(':memory:')` starts with both stores empty, and no `.db` or knowledge item
ships with the repo — `demo_real_world.py` seeds one expired standard into an in-memory
store and destroys it when it finishes.

In other words: **it gives you "how to decide whether to believe it", not "what to believe".**

---

## Layout

```
brain/
  core.py           facade: memory → constraints → decision → output
  agent_loop.py     shell: collapses many atomic think() calls into one conversation
  session_store.py  raw conversation turns (never written to memory, never retrieved)
  dualstore.py      KnowledgeStore / MemoryStore, physically isolated
  retrieval.py      DualStoreRetriever + the coverage ledger
  coverage.py       CoverageResult + gap typing + dimension filling
  verify.py         re-verification: query outside → deprecate old → ingest new
  versions.py       version parsing and comparison
  trust.py          source allowlist + content signature (anti-poisoning)
evoc_engine.py      the EVOC costing engine (action pricing, coverage gating, tool dispatch)
constraint_extractor.py  task → root constraints → assumptions/questions
demo_real_world/    the real audit demo (target script + current security standard)
docs/figures/       three architecture figures + the test screenshot
SECURITY_AUDIT.md   pre-release security and privacy audit (including three traps we hit)
scan_secrets.ps1    local secret scan: TruffleHog v3 + regex recall
.secretsignore      the single source of truth for scan allowlisting
tools/              allowlist parsing (Python + PowerShell) + the CI scanner
tests/              contract tests: both implementations must agree line by line
.github/workflows/  CI: two-stage scan on push / PR, fails on any finding
```

---

## Five design invariants

These matter more than any feature. Before changing anything, confirm you have not broken
one of them:

1. **No provenance, no storage** — knowledge without `doc_id`, or memory without `source`,
   raises `ProvenanceError` immediately.
2. **Append, never destroy** — a revision means "mark the old version deprecated + ingest a
   new version"; `delete()` always raises.
3. **Provenance is mandatory** — every knowledge item traces back to `doc_id#chunk_NN`;
   every memory item can answer "who said it, how much do we trust it, does it still hold".
4. **Failure must leave a trace** — refused writes, refused rollbacks, refused poisoning and
   tool errors all produce logs and return values; no exception is swallowed.
5. **No evidence, no inference** — with no valid evidence, `sample / reason / retrieve` are
   all `-inf`; only `ask` or `stop` remain.

---

## Roadmap

Three known gaps are documented in [ROADMAP.md](ROADMAP.md) (Chinese). Community PRs are
welcome.

---

## License

**Apache License 2.0** — see [LICENSE](LICENSE) for the full text.

- Commercial use, modification and redistribution are permitted; keep the copyright notice
  and a copy of the license when redistributing.
- Comes with an explicit **patent grant**: contributors cannot use patents to restrict users.
- If you distribute a modified version, mark the changed files.

```
Copyright 2026 The Epistemic Regulator Authors
```

Third-party dependencies: the core path has none (standard library only). `rich` is used
only by an optional demo client and is distributed under its own license.
