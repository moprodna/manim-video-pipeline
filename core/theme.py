"""视觉设计系统：支持 2024/2025/2026 三代演进主题预设、Z-Index 分层与高阶可视化组件。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence, Tuple

import numpy as np
from manim import (
    BLACK,
    DOWN,
    GREEN,
    ORANGE,
    ORIGIN,
    PI,
    PURPLE,
    PURPLE_B,
    RED,
    RIGHT,
    TEAL,
    TEAL_E,
    UP,
    WHITE,
    YELLOW,
    Arrow,
    ComplexPlane,
    DashedLine,
    Line,
    MathTex,
    Mobject,
    Rectangle,
    Scene,
    SurroundingRectangle,
    Text,
    VGroup,
)


@dataclass(frozen=True)
class Palette:
    """强语义色板定义。"""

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
    ACCENT_GOLD: str = "#E6C27A"
    ACCENT_CYAN: str = "#5BC0EB"
    ACCENT_CORAL: str = "#E06C75"
    ACCENT_SAGE: str = "#98C379"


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


# 三代视觉主题预设（对应 UP 主 2024 -> 2025 -> 2026 的真实美学演进）
CLASSIC_2024 = Palette()

BLUEPRINT_2025 = Palette(
    BG="#061E3B",           # 深海军蓝工程图纸底（源自 2-1 柯西定理几何证明幕）
    GRID_MAIN="#1E5F8C",
    GRID_FINE="#123B59",
    VECTOR_FIELD="#72D687",
    INNER_LOOP="#72D687",
    PATH_MAIN="#F2D06B",
    CARD_BORDER="#6AA9D9",
    HIGHLIGHT="#F2D06B",
    SINGULARITY="#E06C75",
    ALERT="#E06C75",
    TEXT_PRIMARY="#F0F4F8",
)

SLATE_2026 = Palette(
    BG="#1B1C1F",           # 高级深炭灰哑光黑板（源自 2026 卷积与线性移不变系统）
    GRID_MAIN="#2E4C5E",
    GRID_FINE="#24333D",
    VECTOR_FIELD="#98C379", # 鼠尾草绿
    INNER_LOOP="#98C379",
    PATH_MAIN="#5BC0EB",    # 冰青主线
    CARD_BORDER="#4A5568",
    TANGENT="#E6C27A",      # 柔香槟金
    CURL="#E6C27A",
    HIGHLIGHT="#E6C27A",
    NORMAL="#E08E5A",       # 暖陶橙
    DIVERGENCE="#E08E5A",
    SINGULARITY="#E06C75",  # 柔砖红
    ALERT="#E06C75",
    TEXT_PRIMARY="#ECEFF4",
)

THEMES = {
    "classic_2024": CLASSIC_2024,
    "blueprint_2025": BLUEPRINT_2025,
    "slate_2026": SLATE_2026,
}

# 默认兼容现有脚本，推荐新分集在 construct() 中调用 apply_theme(self, "slate_2026")
PALETTE = CLASSIC_2024
Z = ZLayer()
CN_FONT = "Microsoft YaHei"


def apply_theme(scene: Scene, theme_name: str = "slate_2026") -> Palette:
    """一键将场景切换为 classic_2024 / blueprint_2025 / slate_2026 视觉体系。"""
    pal = THEMES.get(theme_name.lower(), SLATE_2026)
    scene.camera.background_color = pal.BG
    return pal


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


def make_neon_glow_text(
    text: str,
    font_size: int = 56,
    core_color: str = "#FFF3D1",
    glow_color: str = "#FF8C32",
) -> VGroup:
    """纯 Manim 多层辉光霓虹文字（复刻 2-1 柯西定理 '全纯 > 可导 > 连续 > 可积' 金橙辉光效果）。"""
    layers = VGroup()
    for stroke_w, op in [(18, 0.10), (12, 0.16), (6, 0.28)]:
        glow = Text(text, font=CN_FONT, font_size=font_size, color=glow_color, weight="BOLD")
        glow.set_stroke(glow_color, width=stroke_w, opacity=op)
        glow.set_fill(glow_color, opacity=op)
        layers.add(glow)
    core = Text(text, font=CN_FONT, font_size=font_size, color=core_color, weight="BOLD")
    layers.add(core)
    layers.set_z_index(Z.OVERLAY)
    return layers


def make_dimension_marker(
    p1: np.ndarray,
    p2: np.ndarray,
    label_tex: str = "d",
    color: str = WHITE,
    tick_len: float = 0.45,
) -> VGroup:
    """工程游标卡尺式精密间距标注（复刻 2-1 柯西定理 ε-δ 角落边界估值视觉）。"""
    vec = p2 - p1
    dist = float(np.linalg.norm(vec[:2]))
    if dist < 1e-6:
        return VGroup()
    u = vec / dist
    perp = np.array([-u[1], u[0], 0.0])

    ext1 = DashedLine(p1 - perp * tick_len * 0.5, p1 + perp * tick_len * 1.2, color=color, stroke_width=2.0)
    ext2 = DashedLine(p2 - perp * tick_len * 0.5, p2 + perp * tick_len * 1.2, color=color, stroke_width=2.0)
    a1 = Arrow(p1 - u * 0.65, p1, buff=0, color=color, stroke_width=2.5, max_tip_length_to_length_ratio=0.35)
    a2 = Arrow(p2 + u * 0.65, p2, buff=0, color=color, stroke_width=2.5, max_tip_length_to_length_ratio=0.35)
    lbl = MathTex(label_tex, font_size=38, color=color).next_to(a2, u + perp * 0.3, buff=0.12)
    return VGroup(ext1, ext2, a1, a2, lbl).set_z_index(Z.OVERLAY)


def build_discrete_bars(
    values: Sequence[float],
    bar_width: float = 0.48,
    spacing: float = 0.9,
    scale_y: float = 0.55,
    color: str = SLATE_2026.ACCENT_CYAN,
    label_tex: str = "x[t]",
) -> VGroup:
    """构建极简冰青离散信号柱状图（复刻 2026《卷积与线性移不变系统》离散序列视觉）。"""
    bars = VGroup()
    num_labels = VGroup()
    idx_labels = VGroup()
    n = len(values)
    axis_len = n * spacing + 1.0
    axis = Arrow(ORIGIN, RIGHT * axis_len, buff=0, color=color, stroke_width=3.0)

    for i, val in enumerate(values):
        h = max(0.08, abs(val) * scale_y)
        cx = (i + 0.8) * spacing
        rect = Rectangle(width=bar_width, height=h, color=color, stroke_width=3.0)
        rect.set_fill(color, opacity=0.38)
        rect.move_to(np.array([cx, h / 2.0 + 0.55, 0.0]))
        bars.add(rect)

        v_lbl = MathTex(str(val), font_size=32, color=color).move_to(np.array([cx, 0.25, 0.0]))
        t_lbl = MathTex(str(i), font_size=32, color=color).move_to(np.array([cx, -0.32, 0.0]))
        num_labels.add(v_lbl)
        idx_labels.add(t_lbl)

    name_x = MathTex(label_tex, font_size=34, color=color).move_to(np.array([-0.35, 0.25, 0.0]))
    name_t = MathTex("t", font_size=34, color=color).move_to(np.array([-0.35, -0.32, 0.0]))
    return VGroup(axis, bars, num_labels, idx_labels, name_x, name_t).set_z_index(Z.CARD_FG)


def make_formula_card(
    *mobjects: Mobject,
    buff: float = 0.28,
    border_color: str = PALETTE.CARD_BORDER,
    border_width: float = 2.0,
    bg_opacity: float = 0.72,
    corner_radius: float = 0.1,
    bg_color: str = PALETTE.BG,
) -> Tuple[VGroup, SurroundingRectangle, VGroup]:
    """为高密度公式/推导组套上半透明深黑毛玻璃底托。"""
    fg_group = VGroup(*mobjects).set_z_index(Z.CARD_FG)
    bg_rect = SurroundingRectangle(
        fg_group,
        buff=buff,
        color=border_color,
        stroke_width=border_width,
        corner_radius=corner_radius,
    )
    bg_rect.set_fill(bg_color, opacity=bg_opacity)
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
    palette: Palette = PALETTE,
) -> Tuple[VGroup, ComplexPlane, ComplexPlane, ComplexPlane]:
    """构建三层景深复平面网格（超细辅助网格 + 主网格 + 坐标轴）。"""
    fx, fy = fine_range if fine_range is not None else (x_range, y_range)
    grid_fine = ComplexPlane(
        x_range=(fx[0], fx[1], fine_step),
        y_range=(fy[0], fy[1], fine_step),
        background_line_style={
            "stroke_color": palette.GRID_FINE,
            "stroke_width": 1.0,
            "stroke_opacity": 0.42,
        },
        axis_config={"stroke_opacity": 0.0},
    ).set_z_index(Z.GRID_FINE)

    grid_main = ComplexPlane(
        x_range=(x_range[0], x_range[1], 1),
        y_range=(y_range[0], y_range[1], 1),
        background_line_style={
            "stroke_color": palette.GRID_MAIN,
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
        axis_config={"stroke_color": palette.TEXT_PRIMARY, "stroke_width": 2.0, "stroke_opacity": 0.65},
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
