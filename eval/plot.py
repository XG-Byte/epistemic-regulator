# -*- coding: utf-8 -*-
"""metrics.csv → 三张图（eval/out/*.png）。

图 1  fabrication × coverage   —— 最重要：你想待在哪
图 2  cost per task vs 严重度
图 3  unknown vs 严重度
"""
from __future__ import annotations

import csv
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
ARMS = ("ours", "no_repair", "scalar_rag")
LABEL = {"ours": "ours (gap-typed)", "no_repair": "no repair (ask only)",
         "scalar_rag": "scalar RAG (answer anyway)"}
COLOR = {"ours": "#2ea043", "no_repair": "#d29922", "scalar_rag": "#cf222e"}
MARK = {"ours": "o", "no_repair": "s", "scalar_rag": "^"}

plt.rcParams["font.size"] = 11
plt.rcParams["axes.spines.top"] = False
plt.rcParams["axes.spines.right"] = False


def load():
    with open(os.path.join(OUT, "metrics.csv"), encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def fig_tradeoff(rows, path):
    fig, ax = plt.subplots(figsize=(7.2, 4.6))
    for arm in ARMS:
        pts = [r for r in rows if r["arm"] == arm]
        xs = [float(r["coverage"]) for r in pts]
        ys = [float(r["fabrication"]) for r in pts]
        ax.plot(xs, ys, marker=MARK[arm], color=COLOR[arm], label=LABEL[arm],
                linewidth=1.6, markersize=7, alpha=0.9)
        for r, x, y in zip(pts, xs, ys):
            if float(r["severity"]) in (0.0, 0.6, 1.0):
                ax.annotate("sev %.1f" % float(r["severity"]), (x, y),
                            textcoords="offset points", xytext=(7, 6),
                            fontsize=8, color=COLOR[arm])
    ax.set_xlabel("coverage  (needs answered WITH evidence)")
    ax.set_ylabel("fabrication  (answered without evidence)")
    ax.set_title("The trade-off that matters\nbottom-right = only what can be backed",
                 loc="left", fontsize=11)
    ax.set_xlim(-0.03, 1.03)
    ax.set_ylim(-0.03, 1.03)
    ax.grid(alpha=0.25, linestyle=":")
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    fig.tight_layout()
    fig.savefig(path, dpi=180)
    plt.close(fig)


def fig_cost(rows, path):
    fig, ax = plt.subplots(figsize=(7.2, 4.0))
    for arm in ARMS:
        pts = sorted([r for r in rows if r["arm"] == arm], key=lambda r: float(r["severity"]))
        ax.plot([float(r["severity"]) for r in pts],
                [float(r["cost_per_task"]) for r in pts],
                marker=MARK[arm], color=COLOR[arm], label=LABEL[arm], linewidth=1.6)
    ax.set_xlabel("gap severity  (share of broken needs)")
    ax.set_ylabel("cost per task")
    ax.set_title("Cost grows with how much is broken", loc="left", fontsize=11)
    ax.grid(alpha=0.25, linestyle=":")
    ax.legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(path, dpi=180)
    plt.close(fig)


def fig_unknown(rows, path):
    fig, ax = plt.subplots(figsize=(7.2, 4.0))
    for arm in ARMS:
        pts = sorted([r for r in rows if r["arm"] == arm], key=lambda r: float(r["severity"]))
        ax.plot([float(r["severity"]) for r in pts],
                [float(r["unknown"]) for r in pts],
                marker=MARK[arm], color=COLOR[arm], label=LABEL[arm], linewidth=1.6)
    ax.set_xlabel("gap severity")
    ax.set_ylabel("declared unknown  (said \"cannot verify\")")
    ax.set_title("Honesty: say you don't know instead of guessing", loc="left", fontsize=11)
    ax.grid(alpha=0.25, linestyle=":")
    ax.legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(path, dpi=180)
    plt.close(fig)


def main() -> int:
    rows = load()
    os.makedirs(OUT, exist_ok=True)
    fig_tradeoff(rows, os.path.join(OUT, "fig1-tradeoff.png"))
    fig_cost(rows, os.path.join(OUT, "fig2-cost.png"))
    fig_unknown(rows, os.path.join(OUT, "fig3-unknown.png"))
    print("写入 3 张图到", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
