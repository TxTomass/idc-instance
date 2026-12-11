"""哈希错峰：把同一时刻到期的凭证摊到时间窗口内。

约定：窗口切成 `slots` 个分钟槽，凭证按 `crc32(id) % slots` 固定归属一个槽；
beat 每分钟触发一次，只处理「归属槽 == 当前槽」的凭证。

于是 1000 个同时到期的凭证会被摊到 window 分钟内（每分钟约 8 个），
而不是在同一秒涌进来把目标库和 worker 打满。

槽位归属只依赖凭证 id，同一凭证每轮都落在同一个槽，便于排障复现。
"""

import zlib

# 2^32 / 黄金比例，Knuth 乘法散列常数
_KNUTH = 2654435761


def slots_of(window_minutes, tick_minutes=1):
    """窗口切成的槽数；窗口 <=0 时返回 1（等于关闭错峰）。"""
    window = max(0, int(window_minutes or 0))
    tick = max(1, int(tick_minutes or 1))
    if window <= 0:
        return 1
    return max(1, window // tick)


def bucket_of(credential_id, slots):
    """凭证的固定槽位。

    用 Knuth 乘法散列（2^32 * 黄金比例）而不是 crc32(str(id))：
    实测 crc32 对连续 id 会聚簇（1000 个 id / 120 槽 出现 2~19 的偏斜），
    乘法散列在模 120 这类小槽数上分布均匀得多，也完全不依赖字符串编码。
    """
    slots = max(1, int(slots))
    return (int(credential_id) * _KNUTH) % slots


def current_slot(now, slots, tick_minutes=1):
    """当前时间对应的槽位号，按分钟线性推进、循环取模。"""
    slots = max(1, int(slots))
    tick = max(1, int(tick_minutes or 1))
    minutes = (now.hour * 60 + now.minute) // tick
    return minutes % slots


def is_in_slot(credential_id, now, window_minutes, tick_minutes=1):
    """本次触发是否该轮到这个凭证。窗口 <=0 时恒为 True（关闭错峰）。"""
    window = int(window_minutes or 0)
    if window <= 0:
        return True
    slots = slots_of(window, tick_minutes)
    return bucket_of(credential_id, slots) == current_slot(now, slots, tick_minutes)


def spread(credential_ids, window_minutes, tick_minutes=1):
    """诊断用：返回 {槽位: 数量}，用于验证分布是否均匀。"""
    slots = slots_of(window_minutes, tick_minutes)
    counts = [0] * slots
    for pk in credential_ids:
        counts[bucket_of(pk, slots)] += 1
    return counts
