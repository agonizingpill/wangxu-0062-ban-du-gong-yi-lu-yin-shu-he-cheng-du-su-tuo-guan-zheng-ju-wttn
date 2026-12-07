"""bell_eval 的语义自测：离线回放一致性、迟到补齐、断线重试不重复响铃、判类规则。

直接运行：/opt/solo2611/python/bin/python -I /workspace/rehearsal/test_bell.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from bell_eval import (  # noqa: E402
    BellEngine, RingLedger, build_reference_corpus, classify,
    evaluate, fit_fast_line, first_ring_seq, line_flags,
)


def test_classify_rules():
    assert classify(None, 7)[0] == "miss_none"          # 没响 = 漏
    assert classify(6, 7) == ("miss_early", -1)         # 起点前响 = 抢响 = 漏
    assert classify(7, 7) == ("reported", 0)           # 起点窗响，等待 0
    assert classify(9, 7) == ("reported", 2)          # 起点后第 2 窗，等 2 窗
    print("ok classify_rules")


def test_engine_matches_batch_replay():
    model, limit, _, _ = fit_fast_line()
    tapes = build_reference_corpus()
    checked = 0
    for tape in tapes:
        flags = line_flags(model, limit, tape.rates)
        for k in (1, 2):
            expected = first_ring_seq(flags, k)
            eng = BellEngine(model, limit, k=k)
            got = None
            for seq, rate in enumerate(tape.rates, start=1):
                emitted = eng.submit("CH-TEST", seq, rate)
                if emitted:
                    got = emitted[0]["seq"]
            assert got == expected, (tape.code, k, got, expected)
            checked += 1
    print(f"ok engine_matches_batch_replay ({checked} tape×policy)")


def test_late_window_backfill_then_judge():
    """seq3 迟到：先到的 1,2,4.. 不得提前判；seq3 补齐后按序补判，结果与整带回放一致。"""
    model, limit, _, _ = fit_fast_line()
    tape = next(t for t in build_reference_corpus() if t.code == "T02")
    flags = line_flags(model, limit, tape.rates)
    expected_p2 = first_ring_seq(flags, 2)
    assert expected_p2 is not None  # T02 在主规格里是连超两窗可报的盘

    eng = BellEngine(model, limit, k=2)
    # 先投 1、2（滞后输入），再投 4..24（缺 seq3）
    for seq in (1, 2):
        assert eng.submit("CH-LATE", seq, tape.rates[seq - 1]) == []
    for seq in range(4, len(tape.rates) + 1):
        assert eng.submit("CH-LATE", seq, tape.rates[seq - 1]) == []
    assert eng.ring is None and eng.next_seq == 3  # 卡在缺窗处，未往后判
    # 迟到的 seq3 补齐 -> 连续补判 3..24
    emitted = eng.submit("CH-LATE", 3, tape.rates[2])
    assert emitted and emitted[0]["seq"] == expected_p2, (emitted, expected_p2)
    assert eng.next_seq == len(tape.rates) + 1
    print(f"ok late_window_backfill (ring at seq {expected_p2} after gap filled)")


def test_retry_does_not_ring_twice():
    model, limit, _, _ = fit_fast_line()
    tape = next(t for t in build_reference_corpus() if t.code == "T04")
    flags = line_flags(model, limit, tape.rates)
    expected = first_ring_seq(flags, 2)
    assert expected is not None

    with tempfile.TemporaryDirectory() as td:
        ledger_path = Path(td) / "rings.jsonl"
        # 第一次直播：正常投完整批
        eng1 = BellEngine(model, limit, k=2, ledger=RingLedger(ledger_path))
        events1 = []
        for seq, rate in enumerate(tape.rates, start=1):
            events1.extend(eng1.submit("CH-RETRY", seq, rate))
        assert len(events1) == 1 and events1[0]["seq"] == expected
        assert len(RingLedger(ledger_path).fired) == 1

        # 断线重试：新引擎 + 同一持久台账，整批重投（模拟重连后补发）
        eng2 = BellEngine(model, limit, k=2, ledger=RingLedger(ledger_path))
        events2 = []
        for seq, rate in enumerate(tape.rates, start=1):
            events2.extend(eng2.submit("CH-RETRY", seq, rate))
        assert events2 == [] and eng2.events == []
        assert eng2.ring is not None and eng2.ring["seq"] == expected  # 读到既有铃记录
        # 同引擎内重复投递已判过的窗，也不再响
        events3 = eng1.submit("CH-RETRY", expected, tape.rates[expected - 1])
        assert events3 == []
        assert len(RingLedger(ledger_path).fired) == 1
    print("ok retry_idempotent_one_ring_per_chapter (durable ledger)")


def test_gate_and_choice_on_reference_corpus():
    model, limit, _, _ = fit_fast_line()
    ev = evaluate(build_reference_corpus(), model, limit)
    s = ev["summary"]
    assert s[1]["eliminated_by_normal_gate"] is True, "一窗规则应在含波动的正常带上响过"
    assert len(s[1]["normal_ring_tapes"]) >= 6
    assert s[2]["eliminated_by_normal_gate"] is False, "连两窗规则在参考正常带上应零响"
    assert ev["choice"]["policy"] == 2
    print(f"ok gate_and_choice: P1 eliminated by {s[1]['normal_ring_tapes']}; "
          f"P2 survives; P2 misses={s[2]['misses']}, "
          f"mean_wait={s[2]['mean_wait_windows']:.3f}")


def _run_all():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
    print(f"\nALL {len(fns)} TESTS PASSED")


if __name__ == "__main__":
    _run_all()
