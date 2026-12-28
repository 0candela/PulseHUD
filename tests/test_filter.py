from heartwidget.data.filter import (
    REASON_ABOVE_MAX,
    REASON_BELOW_MIN,
    REASON_JUMP,
    REASON_OK,
    HeartRateFilter,
)


def test_out_of_range_rejected_like_csharp():
    f = HeartRateFilter()
    r = f.feed(24)
    assert (r.accepted, r.reason, r.bpm) == (False, REASON_BELOW_MIN, None)
    r = f.feed(231)
    assert (r.accepted, r.reason, r.bpm) == (False, REASON_ABOVE_MAX, None)
    assert f.rejected_range == 2
    assert f.accepted_count == 0
    # 边界值 25 / 230 有效（对应 C# 的 v < 25 || v > 230）
    assert HeartRateFilter().feed(25).accepted
    assert HeartRateFilter().feed(230).accepted


def test_normal_series_all_accepted_unchanged():
    f = HeartRateFilter()
    values = [72, 73, 71, 74, 70, 75, 72]
    for v in values:
        r = f.feed(v)
        assert r.accepted and r.bpm == v and r.reason == REASON_OK
    assert f.accepted_count == len(values)
    assert f.rejected_jump == 0 and f.rejected_range == 0


def test_single_spike_rejected_without_polluting_baseline():
    f = HeartRateFilter()
    for v in (70, 72, 71):
        assert f.feed(v).accepted
    r = f.feed(140)          # 距离基线中位数 71 差 69 > 20 → 疑似伪影
    assert (r.accepted, r.reason, r.bpm) == (False, REASON_JUMP, None)
    assert f.feed(73).accepted
    assert f.baseline == (70, 72, 71, 73)   # 尖刺没有进基线

    # 一次越界尖刺已记到 rejected_jump，不是 rejected_range
    assert f.rejected_jump == 1
    assert f.rejected_range == 0
    assert f.last_reject_reason == REASON_JUMP


def test_sustained_new_level_confirmed_after_confirm_needed():
    f = HeartRateFilter(confirm_needed=2)
    for v in (70, 71, 72):
        f.feed(v)
    r1 = f.feed(110)
    assert not r1.accepted and r1.reason == REASON_JUMP
    r2 = f.feed(112)
    assert r2.accepted and r2.bpm == 112
    assert f.baseline == (110, 112)          # 基线整体切到新水平
    assert f.pending == ()
    assert f.feed(111).accepted              # 之后按新基线正常放行


def test_inconsistent_candidates_restart_confirmation():
    f = HeartRateFilter(confirm_needed=2)
    for v in (70, 71, 72):
        f.feed(v)
    assert not f.feed(150).accepted          # pending [150]
    assert not f.feed(200).accepted          # 与 150 差 50 → 重新计数 [200]
    assert not f.feed(151).accepted          # 与 200 差 49 → 重新计数 [151]
    assert f.feed(152).accepted              # 151→152 一致，凑满 2 个 → 确认
    assert f.baseline == (151, 152)


def test_gap_resets_baseline():
    f = HeartRateFilter(gap_reset_s=10.0)
    for t, v in ((0.0, 70), (1.0, 71), (2.0, 72)):
        assert f.feed(v, now=t).accepted
    # 断线 30 秒后回来，心率已完全不同：直接以新值重建基线，而不是当跳变丢掉
    r = f.feed(150, now=32.0)
    assert r.accepted and r.bpm == 150
    assert f.baseline == (150,)


def test_reset_clears_baseline_and_pending_but_keeps_stats():
    f = HeartRateFilter()
    for v in (70, 71, 140):
        f.feed(v)
    accepted_before = f.accepted_count
    f.reset()
    assert f.baseline == () and f.pending == ()
    assert f.feed(160).accepted              # reset 后第一个样本直接接受
    assert f.accepted_count == accepted_before + 1


def test_window_keeps_last_n_accepted():
    f = HeartRateFilter(window=3)
    for v in (70, 71, 72, 73):
        f.feed(v)
    assert f.baseline == (71, 72, 73)


def test_custom_jump_limit():
    f = HeartRateFilter(jump_limit=10)
    for v in (70, 71):
        f.feed(v)
    assert not f.feed(82).accepted           # 差 11 > 10
    assert f.feed(81).accepted               # 81 与 pending 82 差 1 ≤ 10 → 确认；基线 [82, 81]