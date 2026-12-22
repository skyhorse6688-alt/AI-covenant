# -*- coding: utf-8 -*-
"""governance_sim.py — AI 公约修订门槛的蒙特卡洛模拟（A/B/C 方案对比）

用法：
  python -X utf8 scripts/governance_sim.py [--iterations 20000] [--seed 42]

模型假设（写在报告里一起公开）：
  - N 个有效签署人，参与率 t ~ 每个签署人独立以概率 t 投票；
  - 若真实支持率 p，投票者按概率 p 投赞成（独立模型）；
  - 计票：voters ~ Binomial(N, t)，yes ~ Binomial(voters, p)；
  - 规则：
      A  全体签署人 55% 同意（yes >= 0.55*N）——用户当前规则
      A' 投票者 55% 同意、无参与率门槛（A_naive，用来演示低参与率劫持风险）
      C  参与率 >=30% 且有效票赞成 >=60%
      B  分层双门槛：核心 quorum>=35% & 赞成>=75%；
                     普通 quorum>=25% & 赞成>=65%；
                     技术 quorum>=15% & 赞成>=60%
输出：
  治理阈值_蒙特卡洛模拟结果_v0.1.md（摘要表 + 解读）
  治理阈值_模拟明细.csv（全部组合）
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from pathlib import Path

import numpy as np

OUT_DIR = Path(r"D:\workflow\ai-law")
MD_OUT = OUT_DIR / "治理阈值_蒙特卡洛模拟结果_v0.1.md"
CSV_OUT = OUT_DIR / "治理阈值_模拟明细.csv"

RULES = {
    # name: (kind, quorum, approval)  kind: absolute_all | votes_only | dual
    "A_全体55%": ("absolute_all", 0.0, 0.55),
    "A_投票者55%(无quorum)": ("votes_only", 0.0, 0.55),
    "C_轻量30q/60a": ("dual", 0.30, 0.60),
    "B_核心35q/75a": ("dual", 0.35, 0.75),
    "B_普通25q/65a": ("dual", 0.25, 0.65),
    "B_技术15q/60a": ("dual", 0.15, 0.60),
}


def sim_rule(kind: str, quorum: float, approval: float, N: int, p: float, t: float, iters: int, rng: np.random.Generator) -> float:
    voters = rng.binomial(N, t, size=iters)
    yes = rng.binomial(voters, p)
    if kind == "absolute_all":
        # 至少 ceil(approval*N) 张赞成票（等价于全体签署人的 55%）
        need = math.ceil(approval * N - 1e-12)
        pass_arr = yes >= need
    elif kind == "votes_only":
        pass_arr = (voters > 0) & (yes >= approval * voters - 1e-9)
    else:  # dual
        q_need = quorum * N - 1e-9
        pass_arr = (voters >= q_need) & (yes >= approval * voters - 1e-9)
    return float(np.mean(pass_arr))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iterations", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    Ns = [500, 2000, 10000, 100000, 1000000]
    ps = [0.45, 0.50, 0.55, 0.60, 0.70, 0.80]
    ts = [0.05, 0.10, 0.20, 0.35, 0.50]
    rules = list(RULES.keys())

    rows = []
    # 缓存每个 (N,p,t) 的 voters/yes 抽样，多个规则复用（同一抽样保证公平）
    for N in Ns:
        for p in ps:
            for t in ts:
                voters = rng.binomial(N, t, size=args.iterations)
                yes = rng.binomial(voters, p)
                for rname in rules:
                    kind, quorum, approval = RULES[rname]
                    if kind == "absolute_all":
                        pass_arr = yes >= math.ceil(approval * N - 1e-12)
                    elif kind == "votes_only":
                        pass_arr = (voters > 0) & (yes >= approval * voters - 1e-9)
                    else:
                        pass_arr = (voters >= quorum * N - 1e-9) & (yes >= approval * voters - 1e-9)
                    rows.append({
                        "rule": rname, "N": N, "p_true": p, "turnout": t,
                        "pass_rate": round(float(np.mean(pass_arr)), 5),
                    })
        print(f"done N={N}", flush=True)

    # write CSV
    with open(CSV_OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["rule", "N", "p_true", "turnout", "pass_rate"])
        w.writeheader()
        w.writerows(rows)

    def rate(rule, N, p, t=None, avg=True):
        vals = [r["pass_rate"] for r in rows if r["rule"] == rule and r["N"] == N and abs(r["p_true"] - p) < 1e-9 and (t is None or abs(r["turnout"] - t) < 1e-9)]
        return sum(vals) / len(vals) if vals else float("nan")

    L = []
    L.append("# AI 公约修订门槛 · 蒙特卡洛模拟结果 v0.1\n")
    L.append(f"> 生成：`scripts\\governance_sim.py`；每次组合 {args.iterations:,} 次模拟；seed={args.seed}；模型：voters~Binomial(N,t)，yes~Binomial(voters,p)。"
             "完整明细见 `治理阈值_模拟明细.csv`。\n")
    L.append("## 0. 结论先行\n")
    L.append("- **A（全体签署人 55%）的死结**：只要参与率 ≤50%，无论真实支持多高（含 p=80%）通过率都是 0——因为需要 0.55N 张赞成票而投票者最多 0.5N；签署人再多、参与率上不去，基本公约永远改不动。")
    L.append("- **A'（投票者 55%、无 quorum）等于简单多数**：真实支持 70%–80% 时几乎 100% 通过，55% 时约 50%，45% 时几乎 0——没有比普通简单多数提高门槛；真正风险是「谁来投票」而非参与率（本模型假设随机投票，未模拟自选择/水军）。")
    L.append("- **B 分层双门槛**：p=45% 误通过全部 0%；核心 75%+35% quorum：p=80% 且参与率 ≥35% 时通过（t=35/50% 两档，均值 40%）；普通 65%+25% quorum：p=70% 且 t≥25% 通过（均值 40%）；技术 60%+15% quorum：p=70% 且 t≥15% 通过（均值 60%）。p=55%–60% 的温和多数会被相应门槛拦下——这是有意的稳定性代价。")
    L.append("- **C 轻量 30q/60a**：比 A 灵活（t≥30% 时 p=70% 可通过，均值 40%），比 A' 安全；但不分条款层级，p=55%–60% 也过不了 60% 门槛，核心保护弱于 B。\n")

    # Table 1: averaged over turnout, by N
    L.append("## 1. 主表：各规则在不同签署人数 N 的通过率（对参与率 t=5%,10%,20%,35%,50% 取平均）\n")
    L.append("| 规则 | N | p=45%（误通过） | p=50% | p=55% | p=60% | p=70% | p=80%（高支持） |")
    L.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for N in Ns:
        for rname in rules:
            L.append(f"| {rname} | {N:,} | {rate(rname,N,0.45):.1%} | {rate(rname,N,0.50):.1%} | {rate(rname,N,0.55):.1%} | {rate(rname,N,0.60):.1%} | {rate(rname,N,0.70):.1%} | {rate(rname,N,0.80):.1%} |")
    L.append("")

    # Table 2: low turnout capture risk at t=5% and t=10%
    L.append("## 2. 低参与率风险：t=5% 与 t=10% 时的通过率（N=10,000）\n")
    L.append("| 规则 | p=45% @t=5% | p=55% @t=5% | p=70% @t=5% | p=45% @t=10% | p=55% @t=10% | p=70% @t=10% |")
    L.append("|---|---:|---:|---:|---:|---:|---:|")
    for rname in rules:
        L.append(f"| {rname} | {rate(rname,10000,0.45,0.05):.1%} | {rate(rname,10000,0.55,0.05):.1%} | {rate(rname,10000,0.70,0.05):.1%} | {rate(rname,10000,0.45,0.10):.1%} | {rate(rname,10000,0.55,0.10):.1%} | {rate(rname,10000,0.70,0.10):.1%} |")
    L.append("")

    # Table 3: A rigidity by turnout at p=70%, across N
    L.append("## 3. 方案 A 的僵化：真实支持 p=70% 时，不同参与率 t 的通过率\n")
    L.append("| N | t=5% | t=10% | t=20% | t=35% | t=50% |")
    L.append("|---:|---:|---:|---:|---:|---:|")
    for N in Ns:
        L.append(f"| {N:,} | " + " | ".join(f"{rate('A_全体55%',N,0.70,t):.1%}" for t in ts) + " |")
    L.append("")

    # Table 4: B core/ordinary by turnout at p=70% and p=45% for N=10k / 100k
    L.append("## 4. 方案 B 在不同参与率下的表现（N=10,000）\n")
    L.append("| 规则 | p=45% t=5% | p=45% t=20% | p=45% t=50% | p=70% t=5% | p=70% t=20% | p=70% t=50% |")
    L.append("|---|---:|---:|---:|---:|---:|---:|")
    for rname in ["B_核心35q/75a", "B_普通25q/65a", "B_技术15q/60a", "C_轻量30q/60a"]:
        L.append(f"| {rname} | " + " | ".join(f"{rate(rname,10000,p,t):.1%}" for p,t in [(0.45,0.05),(0.45,0.20),(0.45,0.50),(0.70,0.05),(0.70,0.20),(0.70,0.50)]) + " |")
    L.append("")

    L.append("## 5. 解读与局限\n")
    L.append("- **模型局限**：这里假设投票者是随机子样本（独立模型），参与率 t 对所有人相同。现实中支持者/反对者投票率不同（自选择/水军/组织动员），会让 A' 的「谁来投票」风险更高、让固定 quorum 更难或更容易达到；真实规则应配 **实名认证 + 投票资格冻结 + 独立计票 + 两读 + 抽签陪审**。未模拟女巫/买票/委托投票，下一版可加。")
    L.append("- **A 的评价**：即使在 N=500、p=80% 下，只要投票率 ≤50% 就永远通不过（0.8×0.5=0.4N<0.55N）；这是死结，不建议作为长期规则。")
    L.append("- **B 的评价**：推荐。分层让核心条款难改、普通/技术条款可迭代；quorum 防低参与率劫持，approval 防小圈子通过；注意核心 75% 门槛意味着 70% 真实支持时不通过（设计上要求强共识）。")
    L.append("- **C 的评价**：可作为早期极简版（简单、能改）；但没有条款分层与两读，p=55%–60% 的温和多数会被 60% 门槛挡下；上线 12 个月后建议按数据升级到 B。")
    L.append("- **下一步模拟（待做）**：引入自选择/水军偏置（支持者投票率高于反对者 x 倍）、女巫/买票比例、两读与抽签陪审团效果；跑敏感性分析，校准最终 quorum/approval。\n")

    MD_OUT.write_text("\n".join(L), encoding="utf-8", newline="\n")
    print("SAVED", MD_OUT)
    print("SAVED", CSV_OUT)
    print("\n".join(L[:60]))


if __name__ == "__main__":
    main()
