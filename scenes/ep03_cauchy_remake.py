"""三个柯西结果，用同一条正向围道和同一个多项式贯穿。"""

from pathlib import Path

import yaml
from manim import (
    DOWN, LEFT, RIGHT, UP, Arrow, Circle, Create, Dot, Ellipse, FadeIn,
    FadeOut, MathTex, MoveAlongPath, Transform, VGroup, linear,
)

from core.math_viz import zb
from core.synced_scene import SyncedMathScene
from core.theme import Z, apply_theme, build_three_layer_grid, make_cn_label, make_formula_card, make_spotlight


class CauchyScene(SyncedMathScene):
    episode_id = "ep03_cauchy_remake"

    def setup(self):
        super().setup()
        self.palette = apply_theme(self, "slate_2026")
        spec_path = Path(__file__).resolve().parents[1] / "specs" / f"{self.episode_id}.yaml"
        spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
        self.beats = {
            beat["id"]: beat
            for scene in spec["scenes"]
            for beat in scene["beats"]
        }

    def equation(self, beat_id, index=0, font_size=47):
        return MathTex(self.beats[beat_id]["formulas"][index], font_size=font_size, color=self.palette.TEXT_PRIMARY)

    def title(self, text):
        return make_cn_label(text, font_size=45, color=self.palette.TEXT_PRIMARY).move_to([2.5, 2.45, 0])

    def note(self, text):
        return make_cn_label(text, font_size=26, color=self.palette.TEXT_PRIMARY).move_to(zb(2.5, -1.55))

    def card(self, *rows):
        content = VGroup(*rows).arrange(DOWN, buff=0.34)
        if content.width > 7.4:
            content.scale_to_fit_width(7.4)
        card, _, _ = make_formula_card(
            content, border_color=self.palette.CARD_BORDER, border_width=2,
            bg_color="#131518", bg_opacity=0.92,
        )
        return card.move_to([2.5, 0.40, 0])

    def contour(self):
        center = zb(-3.85, 0.25)
        curve = Ellipse(width=4.55, height=3.45, color=self.palette.PATH_MAIN, stroke_width=4)
        curve.set_fill(self.palette.PATH_MAIN, opacity=0.10).move_to(center).set_z_index(Z.PATH)
        axes, _, _, _ = build_three_layer_grid(
            x_range=(-3, 3), y_range=(-2.5, 2.5), fine_step=0.5,
            with_coordinates=False, palette=self.palette,
        )
        axes.scale(0.84).move_to(center).set_opacity(0.32)
        top = curve.get_top()
        arrow = Arrow(
            top + 0.39 * RIGHT, top + 0.43 * LEFT, buff=0,
            color=self.palette.PATH_MAIN, stroke_width=5, tip_length=0.18,
        )
        label = MathTex("C", color=self.palette.PATH_MAIN, font_size=38).move_to(top + 0.38 * UP + 0.9 * RIGHT)
        arrow.set_z_index(Z.SAMPLER)
        label.set_z_index(Z.OVERLAY)
        return VGroup(axes, curve, arrow, label)

    def interior_point(self, formula, y=0.55):
        dot = Dot([-3.05, y, 0], color=self.palette.HIGHLIGHT, radius=0.09).set_z_index(Z.SAMPLER)
        label = MathTex(formula, color=self.palette.HIGHLIGHT, font_size=35).next_to(dot, DOWN, buff=0.15)
        return VGroup(dot, label)


class CauchyTheoremScene(CauchyScene):
    def construct(self):
        diagram = self.contour()
        axes, curve, arrow, label = diagram
        title = self.title("柯西积分定理")
        general = self.card(self.equation("theorem"))
        conditions = self.note("被积函数在围道及其内部的邻域解析")
        marker = Dot(curve.get_start(), color=self.palette.HIGHLIGHT, radius=0.07).set_z_index(Z.SAMPLER)
        hook_title = self.title("走一圈，积分是多少？")
        hook_card = self.card(self.equation("hook"))
        hook_note = self.note("闭路的起点和终点重合")
        self.play_beat(
            "hook", FadeIn(axes), Create(curve), FadeIn(arrow), FadeIn(label),
            FadeIn(hook_title), FadeIn(hook_card), FadeIn(hook_note),
        )
        self.play_beat(
            "theorem", MoveAlongPath(marker, curve, rate_func=linear),
            FadeOut(hook_title), FadeOut(hook_card), FadeOut(hook_note),
            FadeIn(title), FadeIn(general), FadeIn(conditions), breath_time=1.3,
        )
        example = self.card(
            self.equation("theorem_example", index=1, font_size=37),
            self.equation("theorem_example"),
        )
        explanation = self.note("多项式在整个复平面解析")
        contracted = Circle(radius=0.25).match_style(curve).move_to(curve)
        self.play_beat(
            "theorem_example", Transform(curve, contracted), FadeOut(arrow), FadeOut(label),
            FadeOut(marker), FadeOut(general), FadeIn(example), FadeOut(conditions),
            FadeIn(explanation), breath_time=1.4,
        )


class CauchyFormulaScene(CauchyScene):
    def construct(self):
        diagram = self.contour()
        point = self.interior_point(r"\zeta_0")
        title = self.title("柯西积分公式")
        general = self.card(self.equation("formula"))
        explanation = self.note("由边界上的值求出内点的值")
        self.add(diagram)
        self.play_beat(
            "formula", FadeIn(point), FadeIn(title), FadeIn(general), FadeIn(explanation),
        )
        center = point[0].get_center()
        inner = Circle(radius=0.63, color=self.palette.HIGHLIGHT, stroke_width=3).move_to(center)
        top = inner.get_top()
        arrow = Arrow(
            top + 0.25 * RIGHT, top + 0.24 * LEFT, buff=0, color=self.palette.HIGHLIGHT, tip_length=0.16,
        )
        label = MathTex(r"\gamma", color=self.palette.HIGHLIGHT, font_size=33).next_to(inner, UP, buff=0.16)
        inner_loop = VGroup(inner, arrow, label)
        kernel = self.card(
            self.equation("formula_why"),
            self.equation("formula_why", index=1, font_size=32),
        )
        deformation = self.note("外圈和内圈上的积分相等")
        moving_contour = diagram[1].copy().set_z_index(Z.SAMPLER)
        self.add(moving_contour)
        self.play_beat(
            "formula_why", Transform(moving_contour, inner), FadeIn(arrow), FadeIn(label),
            FadeOut(general), FadeIn(kernel), FadeOut(explanation), FadeIn(deformation),
            breath_time=1.3,
        )
        self.remove(moving_contour)
        self.add(inner)
        fixed_point = self.interior_point(r"\zeta_0=1", y=0.25)
        example = self.card(
            self.equation("formula_example", index=1, font_size=38),
            self.equation("formula_example"),
        )
        result = self.note("分母一次幂，代入函数值")
        self.play_beat(
            "formula_example", FadeOut(inner_loop), FadeOut(point), FadeIn(fixed_point),
            FadeOut(kernel), FadeIn(example), FadeOut(deformation), FadeIn(result),
        )


class CauchyDerivativesScene(CauchyScene):
    def construct(self):
        diagram = self.contour()
        point = self.interior_point(r"\zeta_0")
        title = self.title("高阶导数公式")
        general = self.card(
            self.equation("derivative", font_size=44),
            self.equation("derivative", index=1, font_size=32),
        )
        explanation = self.note("导数阶数比对应的分母幂次少一")
        self.add(diagram, point)
        self.play_beat(
            "derivative", point.animate.shift(zb(-0.82, 0.41)),
            FadeIn(title), FadeIn(general), FadeIn(explanation), breath_time=1.4,
        )

        fixed_point = self.interior_point(r"\zeta_0=1", y=0.25)
        example = self.card(
            self.equation("derivative_example", index=1, font_size=35),
            self.equation("derivative_example", font_size=42),
        )
        result = self.note("分母三次幂，代入二阶导数")
        focus = make_spotlight(example[1][0][1], color=self.palette.HIGHLIGHT, buff=0.13, stroke_width=2)
        self.play_beat(
            "derivative_example", FadeOut(point), FadeIn(fixed_point),
            FadeOut(general), FadeIn(example), FadeIn(focus), FadeOut(explanation),
            FadeIn(result), breath_time=1.4,
        )

        rows = VGroup()
        for index, caption in enumerate(("积分为零", "取函数值", "取二阶导数")):
            name = make_cn_label(caption, font_size=28, color=self.palette.PATH_MAIN)
            equation = self.equation("recap", index, font_size=39)
            row = VGroup(name, equation).arrange(RIGHT, buff=0.52)
            equation.align_to(name, LEFT).shift(2.7 * RIGHT)
            rows.add(row)
        rows.arrange(DOWN, aligned_edge=LEFT, buff=0.37).move_to([2.48, 0.30, 0])
        recap_title = self.title("同一条围道，三种结果")
        self.play_beat(
            "recap", FadeOut(title), FadeIn(recap_title),
            FadeOut(example), FadeOut(focus), FadeOut(result), FadeIn(rows), breath_time=1.5,
        )
