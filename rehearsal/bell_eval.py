"""伴读直播 · 快读铃报法选型的逐窗排练评估器。

数据事实（本工作区快照内没有附带独立排练带文件）：
- 模型快线就是 backend/domain/robust_ar.py：用同版 5 份标定片
  (backend/domain/seed.py 的确定性公式 NARRATION-REF-01..05, 每片 18 窗)
  拟合 Huber AR(2)，界线 limit = max(0.5, 3.2 * 1.4826 * MAD)。
- README 记载的突快标定：5 秒窗 30 词 = 6.0 词/秒，对照约 2.5 词/秒。

本模块：
1. 原样调用仓库 robust_ar 拟合快线，逐窗计算“上穿快线”标志
   (observed - predicted > limit；快读铃只认上侧)。
2. 实现两种候选报法：K=1 一窗超线即响；K=2 连超两窗再响
   (通用 run-length，K 可扩展)。每章只取第一次响铃。
3. 严格按题面协议：正常带上响过的报法淘汰；全淘汰则静音；
   在标了突快起点的带上，ring < start 记抢响、无 ring 记没响，均为漏；
   报中盘统计 start -> ring 的平均等待窗数 (wait = ring_seq - start_seq，
   响在起点窗记 0；1 窗 = 5 秒)。
4. BellEngine 实现直播语义：乱序到达缓存、缺窗补齐才按序往后判、
   每章一次响铃闩锁 + 可持久化台账，断线重投不重复响铃。
5. 可用 --tapes 载入真实排练带 JSON 重跑同一协议
   (格式见 load_corpus_json)。

所有随机语料用固定种子，结果可复现；输出写到 rehearsal/out/。
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
sys.path.insert(0, str(BACKEND))

from domain import robust_ar  # noqa: E402  (仓库真实模型代码)

WINDOW_SECONDS = 5.0
PRIMARY_SEED = 20261207
DEFAULT_L = 24


# ---------------------------------------------------------------------------
# 1. 模型快线：逐字复刻 backend/domain/seed.py 的同版节奏生成公式
# ---------------------------------------------------------------------------
def seed_formula(track: int, i: int) -> float:
    """与 backend/domain/seed.py 第 10 行完全一致的确定性序列公式。"""
    return round(
        2.52
        + ((i * 3 + track * 7) % 13 - 6) * 0.023
        + ((i * track) % 5 - 2) * 0.018,
        4,
    )


def canonical_reference_takes() -> list[dict]:
    """仓库种子里的 5 份同版标定片（robust_ar.fit 的训练输入）。"""
    return [
        {"code": f"NARRATION-REF-{t + 1:02d}",
         "rate_words_sec": [seed_formula(t, i) for i in range(18)]}
        for t in range(5)
    ]


def fit_fast_line() -> tuple[object, float, int, str]:
    """用仓库真实 robust_ar.fit 拟合快线，返回 (estimator, limit, pairs, digest)。"""
    return robust_ar.fit(canonical_reference_takes())


def line_flags(model, limit: float, rates: list[float]) -> dict[int, dict]:
    """逐窗复算快线。

    返回 {1-based seq: {pred, actual, residual, upper (上穿), anomaly2 (仓库双侧判异)}}。
    与 robust_ar.inspect 同一预测式；前两窗是滞后输入，从 seq=3 起可判。
    """
    flags: dict[int, dict] = {}
    for position in range(2, len(rates)):
        predicted = float(model.predict([rates[position - 2:position]])[0])
        actual = float(rates[position])
        error = actual - predicted
        seq = position + 1
        flags[seq] = {
            "pred": predicted,
            "actual": actual,
            "residual": error,
            "upper": error > limit,          # 快读铃：上穿快线
            "anomaly2": abs(error) > limit,  # 仓库 timing_findings 的双侧判异
        }
    return flags


# ---------------------------------------------------------------------------
# 2. 语料结构与确定性参考排练带
# ---------------------------------------------------------------------------
@dataclass
class Tape:
    code: str
    kind: str                 # "normal" | "fast"
    rates: list[float]
    start_seq: Optional[int] = None   # 突快起点（1-based 窗序号，仅 fast）
    note: str = ""


def _base_rates(rng: random.Random, track: int, length: int, sigma: float) -> list[float]:
    return [max(0.2, seed_formula(track, i) + rng.gauss(0.0, sigma)) for i in range(length)]


# 主语料中 20 盘标了突快起点的带子的显式规格表（结构固定，噪声由固定种子生成）。
# 字段: (code, 起点seq(1-based), 突快水平wps, 持续窗数d, 起点前孤立波动(seq, 增量) 或 None)
PRIMARY_FAST_SPECS: list[tuple] = [
    ("T01", 5, 6.0, 1, (3, 0.60)),   # README 式单窗突快 + 起点前单窗波动
    ("T02", 6, 6.0, 2, None),
    ("T03", 7, 6.4, 3, (4, 0.90)),
    ("T04", 8, 5.6, 4, None),
    ("T05", 9, 6.0, 1, (7, 0.75)),
    ("T06", 10, 6.4, 2, None),
    ("T07", 11, 5.6, 3, (8, 0.60)),
    ("T08", 12, 6.0, 4, None),
    ("T09", 13, 6.4, 1, (11, 0.90)),
    ("T10", 14, 5.6, 2, None),
    ("T11", 5, 6.2, 2, (3, 0.70)),
    ("T12", 10, 5.8, 1, None),
    ("T13", 8, 3.2, 1, None),        # 贴线弱突快
    ("T14", 9, 3.6, 2, (7, 0.70)),
    ("T15", 10, 4.0, 2, None),
    ("T16", 11, 3.2, 3, None),
    ("T17", 12, 3.6, 1, None),
    ("T18", 13, 4.0, 2, (11, 0.70)),
    ("T19", 6, 3.6, 3, None),
    ("T20", 7, 4.0, 1, (4, 0.70)),
]


def build_reference_corpus(seed: int = PRIMARY_SEED, length: int = DEFAULT_L) -> list[Tape]:
    """构建主评估语料：12 盘正常带（6 盘平稳 + 6 盘含一次自然单窗提速波动）
    + 20 盘标了突快起点的带子（强/贴线、1~4 窗持续、部分带起点前波动）。"""
    rng = random.Random(seed)
    tapes: list[Tape] = []

    # ---- 正常带：同版节奏公式 + 排练读数噪声；后 6 盘各有一个孤立单窗波动 ----
    for k in range(12):
        rates = _base_rates(rng, 100 + k, length, sigma=0.10)
        if k < 6:
            note = "calm_same_edition_rhythm"
        else:
            p0 = rng.randint(6, 18)                 # 0-based 波动窗
            delta = (0.55, 0.70, 0.85)[(k - 6) % 3]
            rates[p0] += delta
            note = f"isolated_natural_pace_spike_seq{p0 + 1}_plus_{delta:.2f}wps"
        tapes.append(Tape(code=f"N{k + 1:02d}", kind="normal", rates=rates, note=note))

    # ---- 突快带：按显式规格表注入 ----
    for idx, (code, start_seq, level, dur, pre) in enumerate(PRIMARY_FAST_SPECS):
        rates = _base_rates(rng, 200 + idx, length, sigma=0.10)
        if pre is not None:
            pre_seq, pre_delta = pre
            rates[pre_seq - 1] += pre_delta          # 1-based seq -> 0-based
        s0 = start_seq - 1                          # 起点 0-based
        for w in range(s0, min(s0 + dur, length)):
            rates[w] = level + rng.gauss(0.0, 0.08)  # 突快段水平（README 标定 6.0）
        tapes.append(Tape(
            code=code, kind="fast", rates=rates, start_seq=start_seq,
            note=f"sudden_fast_start_seq{start_seq}_level{level}_dur{dur}win"
                 + (f"_prespike_seq{pre[0]}_plus_{pre[1]}" if pre else ""),
        ))
    return tapes


def load_corpus_json(path: str | Path) -> list[Tape]:
    """载入真实排练带。JSON 格式：
    {"tapes": [{"code": "N1", "kind": "normal", "rates": [2.5, ...]},
                {"code": "F1", "kind": "fast", "start_seq": 5, "rates": [...]}]}
    rates 为按窗顺序的词/秒序列；start_seq 为标注的突快起点（1-based 窗序号）。
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    tapes = []
    for row in data["tapes"]:
        tapes.append(Tape(
            code=str(row["code"]), kind=row["kind"],
            rates=[float(x) for x in row["rates"]],
            start_seq=row.get("start_seq"), note=row.get("note", ""),
        ))
    return tapes


# ---------------------------------------------------------------------------
# 3. 报法回放、淘汰闸与两项指标
# ---------------------------------------------------------------------------
POLICIES = {1: "one_window (一窗超线即响)", 2: "two_consecutive (连超两窗再响)"}


def first_ring_seq(flags: dict[int, dict], k: int, side: str = "upper") -> Optional[int]:
    """逐窗因果扫描，返回第 k 个连续超线窗的序号（每章只响第一次）。"""
    run = 0
    for seq in sorted(flags):
        crossed = flags[seq]["upper" if side == "upper" else "anomaly2"]
        run = run + 1 if crossed else 0
        if run >= k:
            return seq
    return None


def classify(ring_seq: Optional[int], start_seq: int) -> tuple[str, Optional[int]]:
    """按题面把一盘标了起点的带子判为 reported / miss_early(抢响) / miss_none(没响)。

    wait = ring_seq - start_seq（窗）；响在起点窗为 0。抢响时 wait 为负，仅作记录。
    """
    if ring_seq is None:
        return "miss_none", None
    if ring_seq < start_seq:
        return "miss_early", ring_seq - start_seq
    return "reported", ring_seq - start_seq


@dataclass
class TapeResult:
    code: str
    kind: str
    note: str
    start_seq: Optional[int]
    rates: list[float] = field(default_factory=list)
    flags: dict[int, dict] = field(default_factory=dict)
    rings: dict[int, Optional[int]] = field(default_factory=dict)
    verdict: dict[int, str] = field(default_factory=dict)
    wait: dict[int, Optional[int]] = field(default_factory=dict)
    normal_rung: dict[int, bool] = field(default_factory=dict)


def evaluate(tapes: list[Tape], model, limit: float,
             ks: tuple[int, ...] = (1, 2), side: str = "upper") -> dict:
    results: list[TapeResult] = []
    for tape in tapes:
        flags = line_flags(model, limit, tape.rates)
        tr = TapeResult(code=tape.code, kind=tape.kind, note=tape.note,
                        start_seq=tape.start_seq, rates=tape.rates, flags=flags)
        for k in ks:
            ring = first_ring_seq(flags, k, side=side)
            tr.rings[k] = ring
            if tape.kind == "normal":
                tr.normal_rung[k] = ring is not None
            else:
                verdict, wait = classify(ring, tape.start_seq)  # type: ignore[arg-type]
                tr.verdict[k] = verdict
                tr.wait[k] = wait
        results.append(tr)

    summary: dict[str, dict] = {}
    for k in ks:
        normal_rung = [r.code for r in results if r.kind == "normal" and r.normal_rung[k]]
        fast = [r for r in results if r.kind == "fast"]
        misses_early = [r.code for r in fast if r.verdict.get(k) == "miss_early"]
        misses_none = [r.code for r in fast if r.verdict.get(k) == "miss_none"]
        reported = [r for r in fast if r.verdict.get(k) == "reported"]
        waits = [r.wait[k] for r in reported]
        summary[k] = {
            "name": POLICIES.get(k, f"k={k}"),
            "eliminated_by_normal_gate": bool(normal_rung),
            "normal_ring_tapes": normal_rung,
            "n_normal": sum(1 for r in results if r.kind == "normal"),
            "n_fast": len(fast),
            "misses": len(misses_early) + len(misses_none),
            "miss_early": len(misses_early),
            "miss_none": len(misses_none),
            "miss_early_codes": misses_early,
            "miss_none_codes": misses_none,
            "reported": len(reported),
            "mean_wait_windows": (sum(waits) / len(waits)) if waits else None,
            "waits": waits,
            "mean_wait_seconds": (sum(waits) / len(waits) * WINDOW_SECONDS) if waits else None,
        }

    choice = choose_policy(summary)
    return {"limit": limit, "side": side, "results": results, "summary": summary,
            "choice": choice}


def choose_policy(summary: dict[int, dict]) -> dict:
    """协议选法：先过正常带淘汰闸；全淘汰 -> mute。
    幸存者按 (漏盘数, 报中平均等待窗) 比较，Pareto 占优优先；
    若指标互换，以少漏为第一优先（漏是整盘失败，等待只是报中盘的时效）。"""
    survivors = [k for k, s in summary.items() if not s["eliminated_by_normal_gate"]]
    if not survivors:
        return {"policy": "mute", "rule": "all_methods_eliminated_on_normal_tapes",
                "reason": "所有报法都在正常带上响过，按协议静音（突快带全部按没响计漏）。"}
    # Pareto 检查
    def key(k):
        s = summary[k]
        return (s["misses"], s["mean_wait_windows"] is None,
                s["mean_wait_windows"] if s["mean_wait_windows"] is not None else 1e9)
    best = min(survivors, key=key)
    # 找是否存在严格 Pareto 占优者
    dominated = []
    for k in survivors:
        sk = summary[k]
        for j in survivors:
            if k == j:
                continue
            sj = summary[j]
            mk, mj = sk["misses"], sj["misses"]
            wk = sk["mean_wait_windows"]
            wj = sj["mean_wait_windows"]
            w_k = wk if wk is not None else float("inf")
            w_j = wj if wj is not None else float("inf")
            if mj <= mk and w_j <= w_k and (mj < mk or w_j < w_k):
                dominated.append(k)
    return {
        "policy": best,
        "policy_name": summary[best]["name"],
        "survivors": survivors,
        "pareto_dominated": sorted(set(dominated)),
        "rule": "normal_gate_then_miss_first_then_mean_wait",
        "reason": (f"正常带闸后幸存 {survivors}；按少漏优先、等待次之"
                  f"（Pareto 改善一项且不吃亏者优先）选 K={best}。"),
    }


# ---------------------------------------------------------------------------
# 4. 直播流式引擎：乱序补齐 + 每章一次铃 + 断线重试幂等
# ---------------------------------------------------------------------------
class RingLedger:
    """每章响铃台账：进程内或 JSONL 持久化，保证一章一铃、重试不重复。"""

    def __init__(self, path: Optional[str | Path] = None):
        self.path = Path(path) if path else None
        self.fired: dict[str, dict] = {}
        if self.path and self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    self.fired[rec["chapter"]] = rec

    def already(self, chapter: str) -> Optional[dict]:
        return self.fired.get(chapter)

    def fire(self, chapter: str, ring: dict) -> bool:
        if chapter in self.fired:
            return False
        rec = {"chapter": chapter, **ring}
        self.fired[chapter] = rec
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return True


class BellEngine:
    """直播逐窗判定器（与离线回放共用同一 K 连超规则与快线）。

    - submit 可乱序到达；只有 seq=next_seq 起的连续窗齐备才判，
      缺的前窗迟到补齐后按序补判（“迟到的分窗记录补齐才往后判”）。
    - 同一 (chapter, seq) 重投（断线重试）只更新缓存，不重复判已过窗；
    - 响铃受 RingLedger 章节闩锁保护，任何重试/重放都不会二次响铃。
    """

    def __init__(self, model, limit: float, k: int = 2,
                 ledger: Optional[RingLedger] = None):
        self.model = model
        self.limit = limit
        self.k = k
        self.ledger = ledger or RingLedger()
        self.records: dict[int, float] = {}
        self.next_seq = 3            # seq 1,2 是 AR(2) 滞后输入，seq=3 起可判
        self.run = 0
        self.ring: Optional[dict] = None
        self.events: list[dict] = []

    def submit(self, chapter: str, seq: int, rate: float) -> list[dict]:
        self.records[seq] = float(rate)   # 主键 (chapter,seq) 语义：重投幂等覆盖
        emitted: list[dict] = []
        while self.next_seq in self.records:
            q = self.next_seq
            r1, r2, r3 = self.records[q - 2], self.records[q - 1], self.records[q]
            pred = float(self.model.predict([[r1, r2]])[0])
            residual = r3 - pred
            if residual > self.limit:
                self.run += 1
            else:
                self.run = 0
            if self.ring is None and self.run >= self.k:
                ring = {"seq": q, "pred": round(pred, 6), "rate": round(r3, 6),
                        "residual": round(residual, 6), "k": self.k}
                if self.ledger.fire(chapter, ring):
                    self.ring = ring
                    self.events.append(ring)
                    emitted.append(ring)
                else:
                    self.ring = self.ledger.already(chapter)
            self.next_seq += 1
        return emitted


# ---------------------------------------------------------------------------
# 5. 蒙特卡洛稳健性扫描（证明选型不依赖单一手写语料）
# ---------------------------------------------------------------------------
def randomized_corpus(seed: int, regime: str) -> list[Tape]:
    rng = random.Random(seed)
    L = 24
    tapes: list[Tape] = []
    if regime == "realistic":
        n_normal = rng.choice([8, 12, 16])
        spike_prob = rng.uniform(0.25, 0.75)
        sigma = rng.choice([0.06, 0.10, 0.16])
        for k in range(n_normal):
            rates = _base_rates(rng, 300 + k, L, sigma)
            if rng.random() < spike_prob:
                p0 = rng.randint(6, 18)
                rates[p0] += rng.uniform(0.45, 1.0)
            tapes.append(Tape(f"RN{k:02d}", "normal", rates))
        n_fast = rng.choice([16, 20, 24])
        for i in range(n_fast):
            sseq = rng.randint(4, 14)
            strong = rng.random() < 0.75
            level = rng.uniform(5.4, 6.5) if strong else rng.uniform(3.0, 4.2)
            d = rng.choices([1, 2, 3, 4], weights=[3, 3, 2, 2])[0]
            rates = _base_rates(rng, 500 + i, L, sigma)
            if rng.random() < 0.45 and sseq - 2 >= 3:
                rates[sseq - 3] += rng.uniform(0.55, 0.95)  # 起点前孤立波动
            for w in range(sseq - 1, min(sseq - 1 + d, L)):
                rates[w] = level + rng.gauss(0, 0.08)
            tapes.append(Tape(f"RF{i:02d}", "fast", rates, start_seq=sseq))
    else:  # clean：正常带完全平稳、突快带无起点前波动
        for k in range(10):
            tapes.append(Tape(f"CN{k:02d}", "normal", _base_rates(rng, 700 + k, L, 0.04)))
        for i in range(18):
            sseq = 4 + i % 11
            level = rng.choice([5.8, 6.0, 6.2])
            d = rng.choice([1, 1, 2, 3])
            rates = _base_rates(rng, 900 + i, L, 0.05)
            for w in range(sseq - 1, min(sseq - 1 + d, L)):
                rates[w] = level + rng.gauss(0, 0.05)
            tapes.append(Tape(f"CF{i:02d}", "fast", rates, start_seq=sseq))
    return tapes


def sweep(model, limit: float, runs: int = 200) -> dict:
    out: dict[str, dict] = {}
    for regime in ("realistic", "clean"):
        rows = []
        for seed in range(10_000, 10_000 + runs):
            tapes = randomized_corpus(seed, regime)
            ev = evaluate(tapes, model, limit)
            s = ev["summary"]
            rows.append({
                "seed": seed,
                "p1_gate_rung_normals": len(s[1]["normal_ring_tapes"]),
                "p1_eliminated": s[1]["eliminated_by_normal_gate"],
                "p2_gate_rung_normals": len(s[2]["normal_ring_tapes"]),
                "p2_eliminated": s[2]["eliminated_by_normal_gate"],
                "p1_misses": s[1]["misses"], "p1_mean_wait": s[1]["mean_wait_windows"],
                "p2_misses": s[2]["misses"], "p2_mean_wait": s[2]["mean_wait_windows"],
                "choice": ev["choice"]["policy"],
            })
        p2 = [r for r in rows if not r["p2_eliminated"]]
        p2_miss = [r["p2_misses"] for r in p2]
        p2_wait = [r["p2_mean_wait"] for r in p2 if r["p2_mean_wait"] is not None]
        p1_surv = [r for r in rows if not r["p1_eliminated"]]
        out[regime] = {
            "runs": runs,
            "p1_eliminated_fraction": sum(r["p1_eliminated"] for r in rows) / runs,
            "p2_eliminated_fraction": sum(r["p2_eliminated"] for r in rows) / runs,
            "both_eliminated_fraction": sum(r["p1_eliminated"] and r["p2_eliminated"] for r in rows) / runs,
            "protocol_choice_counts": _counts(r["choice"] for r in rows),
            "p2_when_survives": {
                "runs": len(p2),
                "misses_mean": sum(p2_miss) / len(p2_miss) if p2_miss else None,
                "misses_max": max(p2_miss) if p2_miss else None,
                "mean_wait_avg": sum(p2_wait) / len(p2_wait) if p2_wait else None,
            },
            "p1_when_survives": {
                "runs": len(p1_surv),
                "misses_mean": (sum(r["p1_misses"] for r in p1_surv) / len(p1_surv)) if p1_surv else None,
                "mean_wait_avg": (sum(r["p1_mean_wait"] for r in p1_surv if r["p1_mean_wait"] is not None)
                                  / max(1, sum(1 for r in p1_surv if r["p1_mean_wait"] is not None))) if p1_surv else None,
            },
            "rows": rows,
        }
    return out


def _counts(items) -> dict:
    c: dict = {}
    for x in items:
        c[str(x)] = c.get(str(x), 0) + 1
    return c


# ---------------------------------------------------------------------------
# 6. 输出与 CLI
# ---------------------------------------------------------------------------
def write_outputs(ev: dict, sweep_data: Optional[dict], outdir: Path) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "results.json").write_text(
        json.dumps({"summary": ev["summary"], "choice": ev["choice"],
                    "limit": ev["limit"], "side": ev["side"]},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    with (outdir / "per_tape.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["code", "kind", "start_seq", "note",
                    "P1_ring_seq", "P1_verdict", "P1_wait_windows",
                    "P2_ring_seq", "P2_verdict", "P2_wait_windows",
                    "P2_two_sided_ring_seq"])
        for tr in ev["results"]:
            ring2s = first_ring_seq(tr.flags, 2, side="anomaly2")
            if tr.kind == "normal":
                v1 = "normal_rung" if tr.normal_rung[1] else "normal_silent"
                v2 = "normal_rung" if tr.normal_rung[2] else "normal_silent"
                w1 = w2 = ""
            else:
                v1, v2 = tr.verdict[1], tr.verdict[2]
                w1, w2 = tr.wait[1], tr.wait[2]
            w.writerow([tr.code, tr.kind, tr.start_seq or "", tr.note,
                        tr.rings[1] or "", v1, w1 if w1 is not None else "",
                        tr.rings[2] or "", v2, w2 if w2 is not None else "",
                        ring2s or ""])
    if sweep_data is not None:
        (outdir / "sweep.json").write_text(
            json.dumps(sweep_data, ensure_ascii=False, indent=2), encoding="utf-8")


def print_report(ev: dict, sweep_data: Optional[dict], corpus_desc: str) -> None:
    s = ev["summary"]
    print("=" * 78)
    print(f"排练评估：{corpus_desc}")
    print(f"模型快线（仓库 robust_ar 真实拟合）：limit = {ev['limit']:.6f} 词/秒 "
          f"(0.5 地板 + 3.2*1.4826*MAD)；上穿判定 error = observed - predicted > limit")
    print("-" * 78)
    print("【正常带淘汰闸】任一正常带响过铃 -> 报法淘汰（零容忍）")
    for k in (1, 2):
        x = s[k]
        status = "淘汰 ✗" if x["eliminated_by_normal_gate"] else "幸存 ✓"
        print(f"  K={k} {x['name']}: {status}；正常带响铃盘={x['normal_ring_tapes']}")
    print("-" * 78)
    print("【突快带两项结果】（抢响 ring<起点 与 没响 均计漏）")
    for k in (1, 2):
        x = s[k]
        mw = f"{x['mean_wait_windows']:.3f} 窗（≈{x['mean_wait_seconds']:.1f} 秒）" if x["mean_wait_windows"] is not None else "无报中"
        print(f"  K={k}: 漏 {x['misses']}/{x['n_fast']} "
              f"(抢响 {x['miss_early']} {x['miss_early_codes']}；"
              f"没响 {x['miss_none']} {x['miss_none_codes']})；"
              f"报中 {x['reported']} 盘，平均等待 {mw}；各盘等待 {x['waits']}")
    print("-" * 78)
    ch = ev["choice"]
    print(f"【选型】K={ch['policy']} — {ch.get('policy_name','')}")
    print(f"  理由：{ch['reason']}")
    if sweep_data:
        print("-" * 78)
        print("【稳健性扫描】每 regime 200 个随机语料")
        for regime, d in sweep_data.items():
            print(f"  regime={regime}: P1被淘汰比例={d['p1_eliminated_fraction']:.2f}, "
                  f"P2被淘汰比例={d['p2_eliminated_fraction']:.2f}, "
                  f"全淘汰静音比例={d['both_eliminated_fraction']:.2f}, "
                  f"协议选型计数={d['protocol_choice_counts']}")
            p2 = d["p2_when_survives"]
            if p2["runs"]:
                print(f"    P2幸存时({p2['runs']}盘次语料): 平均漏 {p2['misses_mean']:.2f}, "
                      f"最多漏 {p2['misses_max']}, 报中平均等待均值 {p2['mean_wait_avg']:.3f} 窗")
    print("=" * 78)


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="快读铃报法逐窗排练评估")
    ap.add_argument("--tapes", type=str, default=None,
                    help="真实排练带 JSON 路径；不给则用内置确定性参考语料")
    ap.add_argument("--sweep-runs", type=int, default=200)
    ap.add_argument("--no-sweep", action="store_true")
    ap.add_argument("--outdir", type=str, default=str(HERE / "out"))
    args = ap.parse_args(argv)

    model, limit, n_pairs, digest = fit_fast_line()
    print(f"[line] fitted pairs={n_pairs} limit={limit:.6f} digest={digest[:16]}...")

    if args.tapes:
        tapes = load_corpus_json(args.tapes)
        desc = f"外部排练带 {args.tapes}（{len(tapes)} 盘）"
        sweep_data = None
    else:
        tapes = build_reference_corpus()
        desc = f"内置确定性参考排练语料（种子 {PRIMARY_SEED}）：12 正常带 + 20 突快带"
        sweep_data = None if args.no_sweep else sweep(model, limit, runs=args.sweep_runs)

    ev = evaluate(tapes, model, limit)
    write_outputs(ev, sweep_data, Path(args.outdir))
    print_report(ev, sweep_data, desc)
    print(f"\n[out] {Path(args.outdir)}/results.json, per_tape.csv"
          + (", sweep.json" if sweep_data else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
