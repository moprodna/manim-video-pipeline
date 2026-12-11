"""视觉设计系统：强语义色板、Z-Index 分层、三层景深网格与高密度降噪公式卡片。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Tuple

from manim import (
    BLACK,
    DOWN,
    GREEN,
    ORANGE,
    PI,
    PURPLE,
    PURPLE_B,
    RED,
    TEAL,
    TEAL_E,
    WHITE,
    YELLOW,
    ComplexPlane,
    MathTex,
    Mobject,
    SurroundingRectangle,
    Text,
    VGroup,
)


@dataclass(frozen=True)
class Palette:
    """贯穿全片的强语义色板（源自 3B1B 与复变函数高密度可视化改良规范）。"""

    BG: str = BLACK
    GRID_MAIN: str = TEAL
    GRID_FINE: str = TEAL_E
    VECTOR_FIELD: str = GREEN
    INNER_LOOP: str = GREEN
    PATH_MAIN: str = PURPLE
    CARD_BORDER: str = PURPLE_B
    TANGENT: str = YELLOW
    CURL: str = YELLOW
    HIGHLIGHT: str = YELLOW
    NORMAL: str = ORANGE
    DIVERGENCE: str = ORANGE
    SINGULARITY: str = RED
    ALERT: str = RED
    TEXT_PRIMARY: str = WHITE


@dataclass(frozen=True)
class ZLayer:
    """显式图层层级，杜绝密集向量场与公式卡片互相遮挡。"""

    GRID_FINE: int = 0
    GRID_MAIN: int = 1
    REGION: int = 2
    VECTOR_FIELD: int = 3
    PATH: int = 6
    SAMPLER: int = 8
    CARD_BG: int = 10
    CARD_FG: int = 12
    SPOTLIGHT: int = 15
    OVERLAY: int = 20


PALETTE = Palette()
Z = ZLayer()

# Windows 原生自带中文字体，避免 MiKTeX 缺失 ctex 宏包导致编译卡死
CN_FONT = "Microsoft YaHei"


def make_cn_label(
    text: str,
    font_size: int = 34,
    color: str = PALETTE.TEXT_PRIMARY,
    weight: str = "NORMAL",
) -> Text:
    """创建中文无衬线标签，自动应用层级置顶。"""
    lbl = Text(text, font=CN_FONT, font_size=font_size, color=color, weight=weight)
    lbl.set_z_index(Z.OVERLAY)
    return lbl


def make_formula_card(
    *mobjects: Mobject,
    buff: float = 0.28,
    border_color: str = PALETTE.CARD_BORDER,
    border_width: float = 2.0,
    bg_opacity: float = 0.72,
    corner_radius: float = 0.1,
) -> Tuple[VGroup, SurroundingRectangle, VGroup]:
    """为高密度公式/推导组套上半透明深黑毛玻璃底托。

    返回:
        (card_group, bg_rect, fg_group)
    """
    fg_group = VGroup(*mobjects).set_z_index(Z.CARD_FG)
    bg_rect = SurroundingRectangle(
        fg_group,
        buff=buff,
        color=border_color,
        stroke_width=border_width,
        corner_radius=corner_radius,
    )
    bg_rect.set_fill(PALETTE.BG, opacity=bg_opacity)
    bg_rect.set_z_index(Z.CARD_BG)
    card_group = VGroup(bg_rect, fg_group)
    return card_group, bg_rect, fg_group


def make_spotlight(
    target: Mobject,
    color: str = PALETTE.HIGHLIGHT,
    buff: float = 0.14,
    stroke_width: float = 3.5,
) -> SurroundingRectangle:
    """激光笔式高亮矩形框，配合 ReplacementTransform 引导观众视线。"""
    box = SurroundingRectangle(
        target,
        buff=buff,
        color=color,
        stroke_width=stroke_width,
    )
    box.set_z_index(Z.SPOTLIGHT)
    return box


def make_vertical_equals(font_size: int = 64, color: str = WHITE) -> MathTex:
    """竖置等号，用于构建自上而下的黑板推导流程图。"""
    eq = MathTex("=", font_size=font_size, color=color)
    eq.rotate(-PI / 2)
    eq.set_z_index(Z.CARD_FG)
    return eq


def build_three_layer_grid(
    x_range: Tuple[float, float] = (-15, 15),
    y_range: Tuple[float, float] = (-9, 9),
    fine_range: Tuple[Tuple[float, float], Tuple[float, float]] | None = None,
    fine_step: float = 0.25,
    with_coordinates: bool = True,
    coord_font_size: int = 24,
) -> Tuple[VGroup, ComplexPlane, ComplexPlane, ComplexPlane]:
    """构建三层景深复平面网格（超细辅助网格 + 青色主网格 + 坐标轴）。

    相比原片全屏 0.04 步长，可通过 fine_range 仅在镜头特写区使用极细步长，
    兼顾精密工程图纸质感与高速渲染性能。
    """
    fx, fy = fine_range if fine_range is not None else (x_range, y_range)
    grid_fine = ComplexPlane(
        x_range=(fx[0], fx[1], fine_step),
        y_range=(fy[0], fy[1], fine_step),
        background_line_style={
            "stroke_color": PALETTE.GRID_FINE,
            "stroke_width": 1.0,
            "stroke_opacity": 0.42,
        },
        axis_config={"stroke_opacity": 0.0},
    ).set_z_index(Z.GRID_FINE)

    grid_main = ComplexPlane(
        x_range=(x_range[0], x_range[1], 1),
        y_range=(y_range[0], y_range[1], 1),
        background_line_style={
            "stroke_color": PALETTE.GRID_MAIN,
            "stroke_width": 2.8,
            "stroke_opacity": 0.55,
        },
        axis_config={"stroke_width": 2.5, "stroke_opacity": 0.85},
    ).set_z_index(Z.GRID_MAIN)

    if with_coordinates:
        grid_main.add_coordinates(font_size=coord_font_size)

    grid_axes = ComplexPlane(
        x_range=(x_range[0], x_range[1], 1),
        y_range=(y_range[0], y_range[1], 1),
        background_line_style={"stroke_opacity": 0.0},
        axis_config={"stroke_color": WHITE, "stroke_width": 2.0, "stroke_opacity": 0.65},
    ).set_z_index(Z.GRID_MAIN)

    group = VGroup(grid_fine, grid_main, grid_axes)
    return group, grid_fine, grid_main, grid_axes


def stack_formula_cards(
    cards: Iterable[Mobject],
    buff: float = 0.35,
    aligned_edge=DOWN,
) -> VGroup:
    """将多张公式卡片垂直整齐排布成黑板推导阶梯。"""
    group = VGroup(*cards)
    group.arrange(DOWN, buff=buff, aligned_edge=aligned_edge)
    return group
