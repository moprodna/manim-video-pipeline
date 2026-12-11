"""复变函数与向量微积分可复用核心可视化组件（源码级黑科技工程封装）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Sequence, Tuple

import numpy as np
from manim import (
    BLUE,
    ORIGIN,
    PI,
    RIGHT,
    UP,
    WHITE,
    Arc,
    Circle,
    Difference,
    Dot,
    Line,
    Mobject,
    ParametricFunction,
    Rectangle,
    Square,
    Triangle,
    Union,
    ValueTracker,
    Vector,
    VGroup,
    VMobject,
)

from core.theme import PALETTE, Z, make_cn_label


def zb(x: float, y: float) -> np.ndarray:
    """二维复平面坐标快捷构造函数。"""
    return x * RIGHT + y * UP


def log_compress_vector(vec: np.ndarray, scale: float = 0.52) -> np.ndarray:
    """对数压缩向量模长，防止 z^2 等函数远离原点时箭头爆炸遮挡画面。"""
    v = np.asarray(vec, dtype=float)
    norm = float(np.linalg.norm(v[:2]))
    if norm < 1e-8:
        return np.array([0.0, 0.0])
    compressed_len = scale * (1.0 + np.log10(max(norm, 1.0)))
    return (v[:2] / norm) * compressed_len


def build_log_vector_field(
    func: Callable[[np.ndarray], np.ndarray],
    x_range: Tuple[int, int, int] = (-13, 14, 2),
    y_range: Tuple[int, int, int] = (-7, 8, 2),
    color: str = PALETTE.VECTOR_FIELD,
    scale: float = 0.55,
    stroke_width: float = 3.5,
) -> VGroup:
    """构建对数压缩手工向量场 VGroup，支持与另一向量场做 ReplacementTransform。"""
    vectors: List[Vector] = []
    for x in range(*x_range):
        for y in range(*y_range):
            point = zb(x, y)
            comp = log_compress_vector(func(point), scale=scale)
            if np.linalg.norm(comp) < 1e-4:
                continue
            arrow = Vector(comp, color=color, stroke_width=stroke_width)
            arrow.shift(point)
            vectors.append(arrow)
    return VGroup(*vectors).set_z_index(Z.VECTOR_FIELD)


def make_singularity_mark(
    pos: np.ndarray,
    label: str | None = None,
    size: float = 0.32,
    color: str = PALETTE.SINGULARITY,
) -> VGroup:
    """创建红色 × 奇点标记（可选附带点名称标签）。"""
    cross = VGroup(
        Line(-size * RIGHT, size * RIGHT, color=color, stroke_width=5),
        Line(-size * UP, size * UP, color=color, stroke_width=5),
    ).rotate(PI / 4, about_point=ORIGIN)
    cross.shift(pos).set_z_index(Z.OVERLAY)
    group = VGroup(cross)
    if label:
        lbl = make_cn_label(label, font_size=28, color=WHITE).next_to(cross, UP, buff=0.14)
        group.add(lbl)
    return group


def build_divergence_micro_cell(
    pos: np.ndarray,
    radius: float = 0.45,
    color: str = PALETTE.DIVERGENCE,
) -> VGroup:
    """构建 8 向放射散度（通量）微元。"""
    base = Vector([0, radius], color=color, stroke_width=3.0)
    rays = VGroup(
        *[base.copy().rotate(k * PI / 4, about_point=ORIGIN) for k in range(8)]
    )
    return rays.shift(pos).set_z_index(Z.SAMPLER)


def build_curl_micro_cell(
    pos: np.ndarray,
    radius: float = 0.36,
    color: str = PALETTE.CURL,
) -> Arc:
    """构建 11/6*PI 缺口圆弧旋度（环量）微元，可配合 Rotate(..., angle=2*TAU) 演出。"""
    arc = Arc(angle=11 / 6 * PI, radius=radius, color=color, stroke_width=4.0)
    return arc.shift(pos).set_z_index(Z.SAMPLER)


class PathSamplingRig:
    """沿参数曲线动态滑动的切向量（黄）/法向量（橙）与抽帧留影采样器。"""

    def __init__(
        self,
        path_func: Callable[[float], np.ndarray],
        t_start: float = 0.0,
        vector_len: float = 0.9,
        sample_stride: float = 0.42,
    ) -> None:
        self.path_func = path_func
        self.vector_len = vector_len
        self.sample_stride = sample_stride
        self.t = ValueTracker(t_start)
        self._last_tan_t = -1e9
        self._last_nor_t = -1e9

        self.dot = Dot(path_func(t_start), color=BLUE, radius=0.12).set_z_index(Z.SAMPLER + 1)
        self.tan_vec = self._make_tangent_vec(t_start)
        self.nor_vec = self._make_normal_vec(t_start)
        self.tan_trail = VGroup().set_z_index(Z.SAMPLER)
        self.nor_trail = VGroup().set_z_index(Z.SAMPLER)

    def unit_tangent(self, t_val: float) -> np.ndarray:
        delta = self.path_func(t_val + 0.01) - self.path_func(t_val)
        norm = float(np.linalg.norm(delta[:2]))
        if norm < 1e-8:
            return np.array([1.0, 0.0])
        return delta[:2] / norm

    def _make_tangent_vec(self, t_val: float) -> Vector:
        u = self.unit_tangent(t_val) * self.vector_len
        return (
            Vector([u[0], u[1]], color=PALETTE.TANGENT, stroke_width=4.0)
            .shift(self.path_func(t_val))
            .set_z_index(Z.SAMPLER + 1)
        )

    def _make_normal_vec(self, t_val: float) -> Vector:
        u = self.unit_tangent(t_val) * self.vector_len
        # 切向量顺时针旋转 90 度得到外法向量
        return (
            Vector([u[1], -u[0]], color=PALETTE.NORMAL, stroke_width=4.0)
            .shift(self.path_func(t_val))
            .set_z_index(Z.SAMPLER + 1)
        )

    def attach_normal_sampling(self) -> None:
        """激活外法向量跟踪并按步长在路径上固化采样残影。"""
        self._last_nor_t = self.t.get_value() - self.sample_stride

        def _up_dot(mob: Mobject) -> None:
            mob.move_to(self.path_func(self.t.get_value()))

        def _up_nor(mob: Mobject) -> None:
            mob.become(self._make_normal_vec(self.t.get_value()))

        def _up_trail(mob: Mobject) -> None:
            cur = self.t.get_value()
            if abs(cur - self._last_nor_t) >= self.sample_stride:
                self._last_nor_t = cur
                mob.add(self._make_normal_vec(cur).set_opacity(0.8))

        self.dot.add_updater(_up_dot)
        self.nor_vec.add_updater(_up_nor)
        self.nor_trail.add_updater(_up_trail)

    def attach_tangent_sampling(self) -> None:
        """激活切向量跟踪并按步长在路径上固化采样残影。"""
        self._last_tan_t = self.t.get_value() - self.sample_stride

        def _up_dot(mob: Mobject) -> None:
            mob.move_to(self.path_func(self.t.get_value()))

        def _up_tan(mob: Mobject) -> None:
            mob.become(self._make_tangent_vec(self.t.get_value()))

        def _up_trail(mob: Mobject) -> None:
            cur = self.t.get_value()
            if abs(cur - self._last_tan_t) >= self.sample_stride:
                self._last_tan_t = cur
                mob.add(self._make_tangent_vec(cur).set_opacity(0.8))

        self.dot.add_updater(_up_dot)
        self.tan_vec.add_updater(_up_tan)
        self.tan_trail.add_updater(_up_trail)

    def clear_updaters(self) -> None:
        self.dot.clear_updaters()
        self.tan_vec.clear_updaters()
        self.nor_vec.clear_updaters()
        self.tan_trail.clear_updaters()
        self.nor_trail.clear_updaters()


@dataclass
class BranchCutBridgeSpec:
    """单条割线通道矩形桥的参数配置。"""

    center: np.ndarray
    length: float
    angle: float = 0.0
    vertical: bool = False  # True 表示沿 Y 轴延伸（宽度为动态变量），False 表示沿 X 轴延伸（高度为动态变量）


class CsgBranchCutRig:
    """2D 矢量布尔运算（Union + Difference）驱动的多孔洞双割线拓扑手术引擎。

    复刻并通用化原片 NonAnalytic 场景的核心黑科技：
    用动态变窄的矩形桥对“挖洞后的外围道”做实时布尔差集，宽度从 initial_gap
    丝滑收窄至 0.002，将多连通边界等价演变为单连通闭合围道。
    """

    def __init__(
        self,
        outer_path: ParametricFunction,
        singularity_positions: Sequence[np.ndarray],
        bridges: Sequence[BranchCutBridgeSpec],
        initial_gap: float = 0.45,
        stroke_color: str = WHITE,
    ) -> None:
        self.outer_path = outer_path
        self.bridges = list(bridges)
        self.stroke_color = stroke_color
        self.gap = ValueTracker(initial_gap)

        # 刻意采用圆、正方形、三角形三种异形小回路，直观传递“形状无关性”
        shapes: List[VMobject] = []
        builders = [
            lambda p: Circle(radius=0.72, fill_opacity=0, color=WHITE).shift(p),
            lambda p: Square(side_length=1.4, fill_opacity=0, color=WHITE).shift(p),
            lambda p: Triangle(fill_opacity=0, color=WHITE).scale(0.85).shift(p),
        ]
        for idx, pos in enumerate(singularity_positions):
            shapes.append(builders[idx % len(builders)](pos))

        self.inner_shapes = shapes
        self.inner_union = self._union_all(shapes)
        self.inner_loops_green = (
            self.inner_union.copy()
            .set_color(PALETTE.INNER_LOOP)
            .set_fill(opacity=0)
            .set_stroke(width=4.0)
            .set_z_index(Z.PATH + 1)
        )
        self.holed_domain = Difference(
            outer_path,
            self.inner_union,
            fill_opacity=0,
            stroke_opacity=1,
            color=stroke_color,
        )
        self.cut_contour = self._compute_cut_contour(initial_gap)
        self.cut_contour.set_z_index(Z.PATH)

    @staticmethod
    def _union_all(mobs: Sequence[VMobject]) -> VMobject:
        acc = mobs[0]
        for item in mobs[1:]:
            acc = Union(acc, item)
        return acc

    def _build_bridges(self, width_val: float) -> VMobject:
        rects: List[VMobject] = []
        for spec in self.bridges:
            if spec.vertical:
                r = Rectangle(width=width_val, height=spec.length)
            else:
                r = Rectangle(width=spec.length, height=width_val)
            r.shift(spec.center)
            if abs(spec.angle) > 1e-6:
                r.rotate(spec.angle, about_point=spec.center)
            rects.append(r)
        return self._union_all(rects)

    def _compute_cut_contour(self, gap_val: float) -> VMobject:
        bridge_union = self._build_bridges(gap_val)
        return Difference(
            self.holed_domain,
            bridge_union,
            fill_opacity=0,
            stroke_opacity=1,
            color=self.stroke_color,
            stroke_width=3.5,
        )

    def attach_shrink_updater(self) -> None:
        """绑定实时布尔重算 updater，配合 self.play(rig.gap.animate.set_value(0.002)) 使用。"""

        def _up(mob: VMobject) -> None:
            mob.become(self._compute_cut_contour(self.gap.get_value()))

        self.cut_contour.add_updater(_up)

    def detach_shrink_updater(self) -> None:
        self.cut_contour.clear_updaters()
