"""微时间轴动效原语与关键词卡点工具（收编自实战重制版与运筹学分镜）。"""

from __future__ import annotations

from typing import Callable, Optional, Tuple

from manim import (
    UP,
    Animation,
    Create,
    FadeIn,
    FadeOut,
    Indicate,
    Mobject,
    Succession,
    VGroup,
    smooth,
    squish_rate_func,
    there_and_back,
)

from core.theme import SLATE_2026


def timing(start: float, end: float, base: Callable[[float], float] = smooth) -> Callable[[float], float]:
    """将动效压缩到当前 beat 时长内的 [start, end] 归一化时间窗口。"""
    s = max(0.0, min(0.98, float(start)))
    e = max(s + 0.02, min(1.0, float(end)))
    return squish_rate_func(base, s, e)


def enter(
    item: Mobject,
    start: float = 0.09,
    end: float = 0.28,
    shift_y: float = 0.08,
) -> FadeIn:
    """微幅上浮淡入，适合公式、标签、卡片在句内指定时段出现。"""
    return FadeIn(item, shift=shift_y * UP, rate_func=timing(start, end))


def appear(
    item: Mobject,
    start: float = 0.10,
    end: float = 0.30,
    shift_y: float = 0.055,
) -> FadeIn:
    """enter 的轻幅别名，适配表格与步骤卡片。"""
    return enter(item, start=start, end=end, shift_y=shift_y)


def leave(*items: Mobject, start: float = 0.0, end: float = 0.15) -> FadeOut:
    """在句首快速清场退场，避免旧元素残留干扰新焦点。"""
    target: Mobject = items[0] if len(items) == 1 else VGroup(*items)
    return FadeOut(target, rate_func=timing(start, end))


def draw(item: Mobject, start: float = 0.10, end: float = 0.42) -> Create:
    """在指定时间窗内描边绘制几何图形或高亮框。"""
    return Create(item, rate_func=timing(start, end))


def pulse(
    item: Mobject,
    start: float = 0.20,
    end: float = 0.55,
    color: str = SLATE_2026.HIGHLIGHT,
    scale_factor: float = 1.20,
) -> Indicate:
    """在指定时间窗内短暂放大着色强调某个关键符号或单元格。"""
    return Indicate(
        item,
        color=color,
        scale_factor=scale_factor,
        rate_func=timing(start, end, base=there_and_back),
    )


def reveal_then_move(motion: Animation, start: float) -> Succession:
    """先在 [start*0.64, start] 渐显目标，再在剩余时间窗内完成移动动画。"""
    s = max(0.05, min(0.90, float(start)))
    return Succession(
        FadeIn(motion.mobject, rate_func=squish_rate_func(smooth, 0.64, 1.0), run_time=s),
        motion.set_run_time(1.0 - s),
    )


def window_from_pair(pair: Tuple[float, float]) -> Tuple[float, float]:
    """规范化 (start, end) 比例区间，供 scene.word_window(...) 衔接使用。"""
    s, e = pair
    s = max(0.0, min(0.95, float(s)))
    e = max(s + 0.04, min(1.0, float(e)))
    return s, e


def enter_at(
    scene,
    beat_id: str,
    keyword: str,
    item: Mobject,
    *,
    span: float = 0.22,
    lead: float = 0.0,
    portion: float = 0.90,
    shift_y: float = 0.08,
    fallback: Optional[Tuple[float, float]] = None,
) -> FadeIn:
    """按配音关键词真实时间戳自动卡点淡入元素（无需手工猜比例）。"""
    s, e = scene.word_window(beat_id, keyword, span=span, lead=lead, portion=portion, fallback=fallback)
    return enter(item, start=s, end=e, shift_y=shift_y)


def draw_at(
    scene,
    beat_id: str,
    keyword: str,
    item: Mobject,
    *,
    span: float = 0.28,
    lead: float = 0.0,
    portion: float = 0.90,
    fallback: Optional[Tuple[float, float]] = None,
) -> Create:
    """按配音关键词真实时间戳自动卡点描边绘制元素。"""
    s, e = scene.word_window(beat_id, keyword, span=span, lead=lead, portion=portion, fallback=fallback)
    return draw(item, start=s, end=e)


def pulse_at(
    scene,
    beat_id: str,
    keyword: str,
    item: Mobject,
    *,
    span: float = 0.28,
    lead: float = 0.0,
    portion: float = 0.90,
    color: str = SLATE_2026.HIGHLIGHT,
    scale_factor: float = 1.20,
    fallback: Optional[Tuple[float, float]] = None,
) -> Indicate:
    """按配音关键词真实时间戳自动卡点高亮强调元素。"""
    s, e = scene.word_window(beat_id, keyword, span=span, lead=lead, portion=portion, fallback=fallback)
    return pulse(item, start=s, end=e, color=color, scale_factor=scale_factor)
