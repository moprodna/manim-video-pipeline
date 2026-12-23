"""原生 Manim 教学设计视觉组件（v0.4）：不变式原理卡、误区对照卡、决策流与思考暂停倒计时。"""

from __future__ import annotations

from typing import Optional, Sequence

import numpy as np
from manim import (
    DOWN,
    LEFT,
    RIGHT,
    UP,
    Arrow,
    FadeIn,
    FadeOut,
    RoundedRectangle,
    VGroup,
    linear,
)

from core.theme import SLATE_2026, Z, make_cn_label, make_formula_card


def make_invariant_banner(
    body: str,
    *,
    title: str = "为什么这样算？",
    max_width: float = 9.2,
) -> VGroup:
    """金边核心原理/不变式卡片，解决“只教步骤没讲为什么”的推导跳跃问题。"""
    head = make_cn_label(title, font_size=26, color=SLATE_2026.ACCENT_GOLD, weight="BOLD")
    text = make_cn_label(body, font_size=30, color=SLATE_2026.TEXT_PRIMARY)
    content = VGroup(head, text).arrange(DOWN, aligned_edge=LEFT, buff=0.18)
    if content.width > max_width:
        content.scale_to_fit_width(max_width)
    card, _, _ = make_formula_card(
        content,
        buff=0.30,
        border_color=SLATE_2026.ACCENT_GOLD,
        border_width=2.4,
        bg_color="#171A21",
        bg_opacity=0.94,
    )
    return card


def make_misconception_card(
    wrong_text: str,
    right_text: str,
    *,
    max_width: float = 10.6,
) -> VGroup:
    """珊红误区 vs 薄荷绿直觉对照卡，用于直击零基础最常踩的概念坑。"""
    w_tag = make_cn_label("常见误解", font_size=24, color=SLATE_2026.ACCENT_CORAL, weight="BOLD")
    w_body = make_cn_label(wrong_text, font_size=27, color=SLATE_2026.TEXT_PRIMARY)
    w_box, _, _ = make_formula_card(
        VGroup(w_tag, w_body).arrange(DOWN, aligned_edge=LEFT, buff=0.16),
        buff=0.26,
        border_color=SLATE_2026.ACCENT_CORAL,
        bg_color="#23191D",
        bg_opacity=0.94,
    )

    r_tag = make_cn_label("真实直觉", font_size=24, color=SLATE_2026.ACCENT_SAGE, weight="BOLD")
    r_body = make_cn_label(right_text, font_size=27, color=SLATE_2026.TEXT_PRIMARY)
    r_box, _, _ = make_formula_card(
        VGroup(r_tag, r_body).arrange(DOWN, aligned_edge=LEFT, buff=0.16),
        buff=0.26,
        border_color=SLATE_2026.ACCENT_SAGE,
        bg_color="#18221D",
        bg_opacity=0.94,
    )

    pair = VGroup(w_box, r_box).arrange(RIGHT, buff=0.45)
    if pair.width > max_width:
        pair.scale_to_fit_width(max_width)
    return pair


def make_decision_flow(
    steps: Sequence[tuple[str, str]],
    *,
    max_width: float = 11.4,
) -> VGroup:
    """横向「识别特征 -> 算法决策 -> 避坑要点」卡片流。"""
    nodes = VGroup()
    colors = (SLATE_2026.ACCENT_CYAN, SLATE_2026.ACCENT_GOLD, SLATE_2026.ACCENT_SAGE, SLATE_2026.ACCENT_CORAL)
    for idx, (heading, detail) in enumerate(steps):
        col = colors[idx % len(colors)]
        h = make_cn_label(heading, font_size=24, color=col, weight="BOLD")
        d = make_cn_label(detail, font_size=26, color=SLATE_2026.TEXT_PRIMARY)
        card, _, _ = make_formula_card(
            VGroup(h, d).arrange(DOWN, aligned_edge=LEFT, buff=0.14),
            buff=0.24,
            border_color=col,
            bg_color="#161920",
            bg_opacity=0.95,
        )
        nodes.add(card)
        if idx + 1 < len(steps):
            arr = Arrow(LEFT * 0.35, RIGHT * 0.35, buff=0, color="#6A7A89", stroke_width=3.0)
            nodes.add(arr)

    nodes.arrange(RIGHT, buff=0.22)
    if nodes.width > max_width:
        nodes.scale_to_fit_width(max_width)
    return nodes


def make_countdown_bar(
    width: float = 6.2,
    height: float = 0.14,
    color: str = SLATE_2026.ACCENT_GOLD,
) -> tuple[VGroup, RoundedRectangle]:
    """创建柔和倒计时进度条，返回 (整组, 可缩放填充条)。"""
    track = RoundedRectangle(
        width=width,
        height=height,
        corner_radius=height / 2,
        stroke_width=1.2,
        stroke_color="#495866",
        fill_color="#12161C",
        fill_opacity=0.95,
    )
    fill = RoundedRectangle(
        width=width,
        height=height,
        corner_radius=height / 2,
        stroke_width=0,
        fill_color=color,
        fill_opacity=0.92,
    )
    fill.align_to(track, LEFT)
    group = VGroup(track, fill).set_z_index(Z.OVERLAY)
    return group, fill


def play_pause_challenge(
    scene,
    beat_id: str,
    question: str,
    *,
    options: Optional[Sequence[str]] = None,
    countdown_sec: float = 3.5,
    tag: str = "暂停思考 · 先自己判断",
) -> VGroup:
    """在任意 SyncedMathScene 中演出聚光灯思考暂停卡 + 真实倒计时进度条，并标记网页端自动暂停点。"""
    badge = make_cn_label(tag, font_size=24, color=SLATE_2026.ACCENT_GOLD, weight="BOLD")
    q_lbl = make_cn_label(question, font_size=36, color=SLATE_2026.TEXT_PRIMARY, weight="BOLD")
    rows = [badge, q_lbl]

    if options:
        opt_group = VGroup()
        for opt in options:
            o_lbl = make_cn_label(opt, font_size=26, color=SLATE_2026.ACCENT_CYAN)
            o_card, _, _ = make_formula_card(
                o_lbl,
                buff=0.18,
                border_color="#3B5368",
                bg_color="#18222C",
                bg_opacity=0.96,
            )
            opt_group.add(o_card)
        opt_group.arrange(RIGHT, buff=0.30)
        if opt_group.width > 9.8:
            opt_group.scale_to_fit_width(9.8)
        rows.append(opt_group)

    bar_group, bar_fill = make_countdown_bar(width=6.4)
    rows.append(bar_group)

    panel_content = VGroup(*rows).arrange(DOWN, buff=0.36)
    if panel_content.width > 10.8:
        panel_content.scale_to_fit_width(10.8)
    card, _, _ = make_formula_card(
        panel_content,
        buff=0.45,
        border_color=SLATE_2026.ACCENT_GOLD,
        border_width=2.6,
        bg_color="#141820",
        bg_opacity=0.96,
    )
    card.move_to(np.array([0.0, 0.25, 0.0]))

    # 播放提问与配音，同时驱动倒计时条平滑耗尽，并把 pause_point 写入 timeline.json
    left_edge = bar_fill.get_left()
    scene.play_beat(
        beat_id,
        FadeIn(card, shift=0.12 * UP),
        breath_time=0.2,
        pause_point=True,
        challenge_question=question,
    )
    if countdown_sec > 0.2:
        scene.play(
            bar_fill.animate.stretch_to_fit_width(0.02, about_edge=LEFT).align_to(left_edge, LEFT),
            run_time=countdown_sec,
            rate_func=linear,
        )
    return card
