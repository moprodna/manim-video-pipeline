"""同一条圆周的三个积分。每一行口播对应一次 play_beat。"""

from pathlib import Path

import numpy as np
import yaml
from manim import (
    DOWN, LEFT, RIGHT, UP, PI, TAU, Arrow, Circle, Create, DashedLine, Dot,
    FadeIn, FadeOut, Line, MathTex, MoveAlongPath, ReplacementTransform,
    Rotating, Succession, Triangle, VGroup, linear, smooth, squish_rate_func,
)

from core.math_viz import make_singularity_mark, zb
from core.synced_scene import SyncedMathScene
from core.theme import (
    SLATE_2026, Z, apply_theme, build_three_layer_grid, make_cn_label,
    make_dimension_marker, make_formula_card,
)

CYAN = SLATE_2026.PATH_MAIN
GOLD = SLATE_2026.HIGHLIGHT
MINT = "#98DBBC"
CORAL = "#FF9486"
INK = SLATE_2026.TEXT_PRIMARY
MUTED = "#AEBECB"
CENTER = zb(-3.78, -0.31)
UNIT = 0.94
ONE = CENTER + UNIT * RIGHT
RADIUS = 2 * UNIT
BOARD_X = 2.58


def enter(item, start=0.09, stop=0.28):
    return FadeIn(item, shift=0.09 * UP, rate_func=squish_rate_func(smooth, start, stop))


def exit_group(*items):
    return FadeOut(VGroup(*items), rate_func=squish_rate_func(smooth, 0, 0.16))


def reveal_then_move(motion, start):
    return Succession(
        FadeIn(motion.mobject, rate_func=squish_rate_func(smooth, 0.64, 1), run_time=start),
        motion.set_run_time(1 - start),
    )


def label(text, x, y, size=28, color=INK):
    return make_cn_label(text, font_size=size, color=color).move_to(zb(x, y))


def row(*items, x=BOARD_X, y=-0.28, width=7.52, gap=0.17):
    group = VGroup(*items).arrange(RIGHT, buff=gap)
    if group.width > width:
        group.scale_to_fit_width(width)
    return group.move_to(zb(x, y))


def reading_point(position, color):
    return VGroup(
        Dot(position, color=color, radius=0.21, fill_opacity=0.12),
        Dot(position, color=color, radius=0.125, fill_opacity=0.30),
        Dot(position, color=color, radius=0.072),
    ).set_z_index(Z.SAMPLER)


def orbit(center, radius, color):
    """半径向量逆时针转 90° 即为正向切向量。"""
    rim = Circle(radius=radius, color=color, stroke_width=4).move_to(center)
    halo = rim.copy().set_stroke(width=14, opacity=0.10)
    group = VGroup(halo, rim)
    for angle in (PI / 4, 5 * PI / 4):
        tip = Triangle(color=color, stroke_width=0, fill_opacity=1)
        tip.scale_to_fit_height(min(0.17, 0.21 * radius)).rotate(angle)
        tip.move_to(center + radius * zb(np.cos(angle), np.sin(angle)))
        group.add(tip)
    return group.set_z_index(Z.PATH)


def plane():
    grid, _, _, _ = build_three_layer_grid(
        x_range=(-3, 3), y_range=(-2, 2), fine_step=0.5,
        with_coordinates=False, palette=SLATE_2026,
    )
    grid.scale(UNIT).move_to(CENTER)
    grid[0].set_stroke(opacity=0.27)
    grid[1].set_stroke(opacity=0.40)
    grid[2].set_stroke(opacity=0.25)
    grid[2].background_lines.set_stroke(opacity=0)
    zero = MathTex("0", font_size=29, color=MUTED).next_to(CENTER, DOWN + LEFT, buff=0.10)
    two = MathTex("2", font_size=29, color=MUTED).next_to(CENTER + RADIUS * RIGHT, DOWN + RIGHT, buff=0.10)
    name = MathTex("C", font_size=40, color=CYAN).move_to(CENTER + zb(-1.36, 1.65))
    return VGroup(grid, zero, two, name)


def pole():
    cross = make_singularity_mark(ONE, size=0.155, color=CORAL)
    name = MathTex("1", font_size=32, color=CORAL).next_to(cross, DOWN, buff=0.08)
    return VGroup(cross, name)


def inner_point():
    dot = reading_point(ONE, GOLD)
    name = MathTex("a", font_size=40, color=GOLD).next_to(dot, DOWN, buff=0.01)
    return VGroup(dot, name)


class CircleLesson(SyncedMathScene):
    episode_id = "ep03_cauchy_refined"

    def setup(self):
        super().setup()
        apply_theme(self, "slate_2026")
        path = Path(__file__).resolve().parents[1] / "specs" / f"{self.episode_id}.yaml"
        spec = yaml.safe_load(path.read_text(encoding="utf-8"))
        self.beats = {b["id"]: b for scene in spec["scenes"] for b in scene["beats"]}

    def math(self, beat, index=0, size=52, color=INK):
        source = self.beats[beat]["formulas"][index]
        return MathTex(source, font_size=size, color=color)

    def heading(self, title, *, zoom=False):
        name = make_cn_label(title, font_size=41, weight="BOLD", color=INK)
        name.move_to(zb(-6.30, 2.54), aligned_edge=LEFT)
        curve = self.math("rotate", 3, 36, MINT) if zoom else self.math("return_trip", 2, 36, CYAN)
        curve.move_to(zb(6.29, 2.54), aligned_edge=RIGHT)
        rule = Line(zb(-6.3, 1.97), zb(6.3, 1.97), stroke_width=1.5, color="#475662")
        return VGroup(name, curve, rule)

    def line(self, cue, *animations, portion=0.90, pause=0.16):
        self.play_beat(
            cue, *animations, anim_run_time=self.get_beat_duration(cue) * portion,
            breath_time=pause, note=self.beats[cue]["speech"],
        )

    def value_formula(self):
        return row(self.math("recover", 0, 55, GOLD), self.math("recover", 1, 55))

    def problem(self):
        return row(self.math("change", 0, 56), self.math("change", 2, 56, CORAL), y=0.13)


class ClosedPath(CircleLesson):
    def construct(self):
        opening = label("定积分与两个端点", 0, 2.38, size=42)
        base = Line(zb(-3.3, -1.18), zb(3.3, -1.18), color=CYAN, stroke_width=5)
        ends = VGroup()
        for pos, var in ((base.get_start(), "a"), (base.get_end(), "b")):
            ends.add(reading_point(pos, GOLD), MathTex(var, color=GOLD).next_to(pos, DOWN, buff=0.30))
        integral = row(
            self.math("endpoints", 0, 66), self.math("endpoints", 1, 66, GOLD),
            x=0, y=0.58, width=11,
        )
        left_side = integral[0].get_center()
        integral[0].set_x(0)
        self.add(opening, integral[0])
        self.line(
            "endpoints", Create(base, rate_func=squish_rate_func(smooth, 0, 0.5)),
            integral[0].animate(rate_func=squish_rate_func(smooth, 0.20, 0.60)).move_to(left_side),
            enter(ends, 0.28, 0.58), enter(integral[1], 0.56, 0.88),
        )

        header = self.heading("闭路积分一定为零吗？")
        self.replace(opening, header)
        axes = plane()
        boundary = orbit(CENTER, RADIUS, CYAN)
        runner = reading_point(boundary[1].get_start(), GOLD)
        question = row(self.math("return_trip", 0, 65), self.math("return_trip", 1, 63, GOLD))
        self.line(
            "return_trip", exit_group(integral, base, ends),
            enter(axes), enter(boundary, 0.15, 0.32), enter(question[0]),
            reveal_then_move(MoveAlongPath(runner, boundary[1], rate_func=linear), 0.24),
            enter(question[1], 0.62, 0.95), portion=0.9,
        )

        self.replace(header, self.heading("柯西积分定理"))
        shade = Circle(radius=RADIUS + 0.14, stroke_width=0, fill_color=MINT, fill_opacity=0.16)
        shade.move_to(CENTER).set_z_index(Z.REGION)
        condition = label("被积函数在闭区域的邻域内解析", BOARD_X, 0.86, 28, MINT)
        law = row(self.math("contraction", 0, 63), self.math("contraction", 1, 65, GOLD), y=-0.63)
        self.line(
            "check_disk", exit_group(runner, question), enter(law[0]),
            enter(condition, 0.30, 0.56), FadeIn(shade, scale=0.20, rate_func=squish_rate_func(smooth, 0.28, 0.94)),
        )
        shrinking = boundary.copy().set_color(MINT)
        self.add(shrinking)
        self.line(
            "contraction", shrinking.animate.scale(0.012, about_point=CENTER),
            enter(law[1], 0.76, 1), portion=0.92, pause=1.25,
        )

        pair = row(self.math("polynomial", 0, 45), self.math("polynomial", 1, 45, MINT), gap=0.70, y=0.8)
        result = row(self.math("polynomial", 2, 58), self.math("polynomial", 3, 58, GOLD), y=-0.85)
        self.line(
            "polynomial", exit_group(shrinking, condition, law), enter(pair),
            enter(result[0], 0.39, 0.65), enter(result[1], 0.74, 1),
            MoveAlongPath(runner, boundary[1], rate_func=linear), portion=0.87,
        )
        self.line(
            "change", exit_group(pair, result, runner, shade), enter(self.problem()),
            enter(pole(), 0.46, 0.69),
            enter(self.math("change", 1, 46, CORAL).move_to(zb(BOARD_X, -1.48)), 0.63, 0.95),
        )


class BoundaryValue(CircleLesson):
    def construct(self):
        header = self.heading("柯西积分公式")
        diagram = VGroup(plane(), orbit(CENTER, RADIUS, CYAN), pole())
        problem = self.problem()
        one = self.math("change", 1, 46, CORAL).move_to(zb(BOARD_X, -1.48))
        self.add(header, diagram, problem, one)
        small = orbit(ONE, 0.62, MINT)
        deforming = diagram[1].copy()
        self.add(deforming)
        gamma = self.math("deform", 2, 34, MINT).next_to(small, UP, buff=0.13)
        equal_loops = VGroup(self.math("deform", 0), self.math("deform", 1, 52, MINT))
        equal_loops.arrange(DOWN, buff=0.44).move_to(zb(BOARD_X, -0.28))
        self.line(
            "deform", exit_group(problem, one), enter(equal_loops[0]),
            ReplacementTransform(deforming, small, rate_func=squish_rate_func(smooth, 0.02, 0.72)),
            enter(gamma, 0.68, 0.88), enter(equal_loops[1], 0.64, 0.98), portion=0.89,
        )

        closeup = orbit(CENTER, 1.69, MINT)
        pivot = make_singularity_mark(CENTER, size=0.13, color=CORAL)
        pivot_label = MathTex("1", font_size=36, color=CORAL).next_to(pivot, DOWN, buff=0.12)
        spoke = Line(CENTER, CENTER + 1.69 * RIGHT, stroke_width=4, color=GOLD)
        arm = VGroup(spoke, reading_point(spoke.get_end(), GOLD))
        arm.set_z_index(Z.SAMPLER)
        radius_label = self.math("rotate", 2, 42, GOLD).move_to(CENTER + zb(0.85, 0.22))
        param = self.math("rotate", 0, 61).move_to(zb(BOARD_X, 0.66))
        limits = self.math("rotate", 1, 49, GOLD).move_to(zb(BOARD_X, -0.80))
        local_title = self.heading("小圆上的一整圈", zoom=True)
        self.replace(header, local_title)
        self.line(
            "rotate", exit_group(diagram, gamma, equal_loops),
            ReplacementTransform(small, closeup, rate_func=squish_rate_func(smooth, 0, 0.25)),
            enter(pivot, 0.20, 0.32), enter(pivot_label, 0.20, 0.32),
            enter(param, 0.22, 0.40), enter(limits, 0.54, 0.79),
            reveal_then_move(Rotating(arm, angle=TAU, about_point=CENTER, rate_func=linear), 0.31),
            enter(radius_label, 0.94, 1), portion=0.94,
        )

        # 两个公因子分别排版，划线跟随各自的真实边界。
        numerator = row(self.math("cancel", 1, 47), self.math("cancel", 2, 47, MINT), gap=0.08)
        denominator = self.math("cancel", 2, 47, MINT)
        bar = Line(LEFT, RIGHT, color=INK, stroke_width=2.3).scale_to_fit_width(numerator.width + 0.18)
        fraction = VGroup(numerator, bar, denominator).arrange(DOWN, buff=0.12)
        ratio = row(
            self.math("cancel", 0, 47), MathTex("=", font_size=46), fraction,
            self.math("cancel", 3, 47), y=-0.30,
        )
        strikes = VGroup(*[
            Line(part.get_corner(DOWN + LEFT), part.get_corner(UP + RIGHT), color=CORAL, stroke_width=5)
            for part in (numerator[1], denominator)
        ]).set_z_index(Z.SPOTLIGHT)
        reduced = self.math("cancel", 4, 52, GOLD).move_to(zb(BOARD_X, -1.72))
        self.line(
            "cancel", exit_group(limits), param.animate.move_to(zb(BOARD_X, 1.22)).scale(0.75),
            enter(ratio, 0.08, 0.34), Create(strikes, rate_func=squish_rate_func(smooth, 0.47, 0.77)),
            enter(reduced, 0.76, 1), portion=0.90,
        )

        circle = VGroup(closeup, arm)
        limit = self.math("limit", 0, 45, MINT).move_to(CENTER + 0.96 * UP)
        differential = self.math("limit", 3, 45).move_to(zb(BOARD_X, 0.68))
        approach = row(self.math("limit", 1, 45), self.math("limit", 2, 48, GOLD), y=-1.10)
        self.line(
            "limit", exit_group(radius_label, param, ratio, strikes, reduced, pivot_label),
            circle.animate.scale(0.16, about_point=CENTER), enter(limit, 0.52, 0.75),
            enter(differential), enter(approach[0], 0.40, 0.65), enter(approach[1], 0.72, 0.98),
        )

        restored = VGroup(plane(), orbit(CENTER, RADIUS, CYAN), pole())
        trace = reading_point(restored[1][1].get_start(), GOLD)
        evaluation = self.math("one_turn", 0, 55).move_to(zb(BOARD_X, 0.64))
        result = row(self.math("one_turn", 1, 54), self.math("one_turn", 2, 58, GOLD), y=-1.10)
        self.replace(local_title, header)
        self.line(
            "one_turn", exit_group(circle, pivot, limit, differential, approach),
            enter(restored), enter(evaluation), enter(result[0], 0.29, 0.55),
            reveal_then_move(MoveAlongPath(trace, restored[1][1], rate_func=linear), 0.20),
            enter(result[1], 0.77, 0.98), portion=0.88, pause=1.2,
        )

        point = inner_point()
        common = self.math("general_value", 0, 56).move_to(zb(BOARD_X, 0.62))
        factor = self.math("general_value", 1, 57, GOLD).move_to(zb(BOARD_X, -1.13))
        self.line(
            "general_value", exit_group(trace, restored[2], evaluation, result),
            enter(point), enter(common, 0.25, 0.53), enter(factor, 0.63, 0.90),
        )
        formula = self.value_formula()
        rays = VGroup()
        for k in range(16):
            start = restored[1][1].point_from_proportion(k / 16)
            # 向内点汇聚时留出字母 a 所在的空隙。
            end = ONE + (start - ONE) * (0.49 / np.linalg.norm(start - ONE))
            rays.add(Line(start, end, color=GOLD, stroke_width=1.8, stroke_opacity=0.48))
        self.line(
            "recover", exit_group(common, factor), enter(formula[1]),
            Create(rays, rate_func=squish_rate_func(smooth, 0.23, 0.84)),
            enter(formula[0], 0.69, 0.94), portion=0.88, pause=1.25,
        )


class HigherDerivatives(CircleLesson):
    def derivative_step(self, beat, index, x):
        arrow = Arrow(LEFT, RIGHT, color=MUTED, buff=0, stroke_width=3, tip_length=0.20)
        operator = self.math(beat, index, 32, MUTED).next_to(arrow, UP, buff=0.10)
        return VGroup(arrow, operator).shift(zb(x, 0.66))

    def construct(self):
        title = self.heading("高阶导数公式")
        diagram = VGroup(plane(), orbit(CENTER, RADIUS, CYAN))
        point = inner_point()
        formula = self.value_formula()
        self.add(title, diagram, point, formula)
        delta = 0.56 * LEFT
        self.line(
            "move_point",
            point.animate(path_arc=PI / 2, rate_func=squish_rate_func(smooth, 0.32, 0.96)).shift(delta),
        )

        a = ONE + delta
        nearest = CENTER + RADIUS * RIGHT
        start, end = a + 0.62 * UP, nearest + 0.62 * UP
        guides = VGroup(*[
            DashedLine(pos, pos + 0.67 * UP, color=GOLD, stroke_width=2, dash_length=0.08)
            for pos in (a, nearest)
        ])
        measure = make_dimension_marker(
            start, end, label_tex=self.beats["separation"]["formulas"][2], color=GOLD, tick_len=0.20,
        )
        measure[-1].move_to((start + end) / 2 + 0.12 * UP)
        bound = row(self.math("separation", 0, 52, GOLD), self.math("separation", 1, 41), gap=0.48, y=0.50)
        interior = label("对内点求导，围道固定", BOARD_X, -1.02, color=MUTED)
        self.line(
            "separation", exit_group(formula), enter(guides), enter(measure, 0.25, 0.50),
            enter(bound, 0.35, 0.60), enter(interior, 0.64, 0.91),
        )

        left = self.math("first", 0, 58).move_to(zb(-4.36, 0.66))
        first_arrow = self.derivative_step("first", 2, -2.37)
        middle = self.math("first", 1, 58, CYAN).move_to(zb(0, 0.66))
        first_note = label("一次求导，分母变成平方", 0, -1.32, 32, CYAN)
        self.line(
            "first", exit_group(diagram, point, guides, measure, bound, interior),
            enter(left), enter(first_arrow, 0.34, 0.55), enter(middle, 0.56, 0.80),
            enter(first_note, 0.72, 0.98),
        )
        second_arrow = self.derivative_step("second", 1, 2.30)
        right = self.math("second", 0, 58, GOLD).move_to(zb(4.66, 0.66))
        second_note = label("两次求导，分母变成立方", 0, -1.32, 32, GOLD)
        self.line(
            "second", exit_group(first_note), enter(second_arrow),
            enter(right, 0.39, 0.65), enter(second_note, 0.62, 0.92),
        )
        steps = VGroup(left, first_arrow, middle, second_arrow, right)
        derivative = row(
            self.math("nth", 0, 51, GOLD), self.math("nth", 1, 51),
            x=0, y=-1.32, width=11.6,
        )
        self.line(
            "nth", exit_group(second_note), enter(derivative[0]),
            enter(derivative[1], 0.30, 0.70), pause=1.25,
        )
        inverse = row(
            self.math("solve", 0, 53), self.math("solve", 1, 53, GOLD),
            x=0, y=-1.32, width=11.6,
        )
        self.line("solve", exit_group(derivative), enter(inverse[0]), enter(inverse[1], 0.40, 0.77))

        example_title = self.heading("分母是三次幂，求几阶导数？")
        self.replace(title, example_title)
        example = self.math("identify", 0, 63).move_to(zb(-3.22, -0.11))
        power = self.math("identify", 1, 55).move_to(zb(3.02, 0.55))
        order = self.math("identify", 2, 60, GOLD).move_to(zb(3.02, -0.98))
        self.line(
            "identify", exit_group(steps, inverse), enter(example),
            enter(power, 0.36, 0.64), enter(order, 0.72, 0.99),
        )
        evaluation = VGroup(*[
            self.math("substitute", i, 44, GOLD if i == 3 else INK) for i in range(4)
        ]).arrange(DOWN, buff=0.36).move_to(zb(3.05, -0.35))
        self.line(
            "substitute", exit_group(power),
            order.animate(rate_func=squish_rate_func(smooth, 0, 0.24)).move_to(zb(-3.22, -1.65)).scale(0.77),
            *[enter(term, t, t + 0.19) for term, t in zip(evaluation, (0.16, 0.31, 0.50, 0.79))],
            portion=0.88,
        )
        answer = row(
            self.math("identify", 0, 60), self.math("answer", 0, 60), self.math("answer", 1, 60, GOLD),
            x=0, y=-0.19, width=11.96,
        )
        _, frame, _ = make_formula_card(
            answer, bg_color="#15191E", border_color=SLATE_2026.CARD_BORDER, buff=0.42,
        )
        self.line(
            "answer", exit_group(example, evaluation, order),
            enter(frame), enter(answer[0]), enter(answer[1], 0.31, 0.58),
            enter(answer[2], 0.76, 0.98), portion=0.9, pause=1.3,
        )

        self.replace(example_title, self.heading("同一条圆周，三个积分"))
        rules = VGroup(*[
            Line(zb(x, 1.48), zb(x, -2.36), color=SLATE_2026.CARD_BORDER, stroke_width=1.6)
            for x in (-2.15, 2.15)
        ])
        columns = VGroup()
        for i, caption in enumerate(("多项式处处解析", "代入函数值", "用二阶导数")):
            x = (i - 1) * 4.30
            name = label(caption, x, 1.30, 28, (MINT, CYAN, GOLD)[i])
            expression = self.math("compare", 3 * i, 45).move_to(zb(x, 0.17))
            calculation = self.math("compare", 3 * i + 1, 37, MUTED).move_to(zb(x, -1.10))
            value = self.math("compare", 3 * i + 2, 50, GOLD).move_to(zb(x, -2.14))
            columns.add(VGroup(name, expression, calculation, value))
        self.line(
            "compare", exit_group(answer, frame), enter(rules),
            enter(columns[0], 0.22, 0.43), enter(columns[1], 0.41, 0.65),
            enter(columns[2], 0.61, 0.87), pause=1.8,
        )
