"""三个柯西结果，用同一条正向围道和同一个多项式贯穿。"""

from pathlib import Path

import yaml
from manim import (
    DOWN, LEFT, RIGHT, TEAL_A, UP, WHITE, YELLOW, Arrow, Circle, Create,
    Dot, Ellipse, FadeIn, FadeOut, Line, MathTex, MoveAlongPath, VGroup,
    linear,
)

from core.synced_scene import SyncedMathScene
from core.theme import make_cn_label, make_formula_card


class CauchyScene(SyncedMathScene):
    episode_id = "ep03_cauchy_formulas"

    def setup(self):
        super().setup()
        spec_path = Path(__file__).resolve().parents[1] / "specs" / f"{self.episode_id}.yaml"
        spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
        self.beats = {
            beat["id"]: beat
            for scene in spec["scenes"]
            for beat in scene["beats"]
        }

    def equation(self, beat_id, index=0, font_size=47):
        return MathTex(self.beats[beat_id]["formulas"][index], font_size=font_size)

    def title(self, text):
        return make_cn_label(text, font_size=45).move_to([2.5, 2.45, 0])

    def note(self, text, y=-1.5, color=WHITE):
        return make_cn_label(text, font_size=26, color=color).move_to([2.5, y, 0])

    def card(self, *rows):
        content = VGroup(*rows).arrange(DOWN, buff=0.34)
        if content.width > 7.4:
            content.scale_to_fit_width(7.4)
        card, _, _ = make_formula_card(content, border_color=TEAL_A, border_width=1.5)
        return card.move_to([2.5, 0.40, 0])

    def contour(self):
        center = 3.85 * LEFT + 0.25 * UP
        curve = Ellipse(width=4.55, height=3.45, color=TEAL_A, stroke_width=4)
        curve.set_fill(TEAL_A, opacity=0.13).move_to(center)
        axis_color = "#45646F"
        axes = VGroup(
            Line(center + 2.64 * LEFT, center + 2.64 * RIGHT, color=axis_color),
            Line(center + 2.13 * DOWN, center + 2.13 * UP, color=axis_color),
        )
        top = curve.get_top()
        arrow = Arrow(
            top + 0.39 * RIGHT, top + 0.43 * LEFT, buff=0,
            color=TEAL_A, stroke_width=5, tip_length=0.18,
        )
        label = MathTex("C", color=TEAL_A, font_size=38).move_to(top + 0.38 * UP + 0.9 * RIGHT)
        return VGroup(axes, curve, arrow, label)

    def interior_point(self, formula, y=0.55):
        dot = Dot([-3.05, y, 0], color=YELLOW, radius=0.09).set_z_index(1)
        label = MathTex(formula, color=YELLOW, font_size=35).next_to(dot, DOWN, buff=0.15)
        return VGroup(dot, label)


class CauchyTheoremScene(CauchyScene):
    def construct(self):
        diagram = self.contour()
        axes, curve, arrow, label = diagram
        title = self.title("柯西积分定理")
        general = self.card(self.equation("theorem"))
        conditions = self.note("被积函数在围道及其内部的邻域解析")
        marker = Dot(curve.get_start(), color=YELLOW, radius=0.07).set_z_index(1)
        self.play_beat(
            "theorem", FadeIn(axes), Create(curve), FadeIn(arrow), FadeIn(label),
            FadeIn(title), FadeIn(general), FadeIn(conditions),
        )
        example = self.card(
            MathTex(r"f(\zeta)=\zeta^3", font_size=37),
            self.equation("theorem_example"),
        )
        explanation = self.note("多项式在整个复平面解析")
        self.play_beat(
            "theorem_example", MoveAlongPath(marker, curve, rate_func=linear),
            FadeOut(general), FadeIn(example), FadeOut(conditions), FadeIn(explanation),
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
        inner = Circle(radius=0.63, color=YELLOW, stroke_width=3).move_to(center)
        top = inner.get_top()
        arrow = Arrow(
            top + 0.25 * RIGHT, top + 0.24 * LEFT, buff=0, color=YELLOW, tip_length=0.16,
        )
        label = MathTex(r"\gamma", color=YELLOW, font_size=33).next_to(inner, UP, buff=0.16)
        inner_loop = VGroup(inner, arrow, label)
        kernel = self.card(
            self.equation("formula_why"),
            MathTex(r"\zeta=\zeta_0+r e^{it},\quad 0\le t\le 2\pi", font_size=32),
        )
        deformation = self.note("外圈和内圈上的积分相等")
        self.play_beat(
            "formula_why", Create(inner), FadeIn(arrow), FadeIn(label),
            FadeOut(general), FadeIn(kernel), FadeOut(explanation), FadeIn(deformation),
        )
        fixed_point = self.interior_point(r"\zeta_0=1", y=0.25)
        example = self.card(
            MathTex(r"f(1)=1", font_size=38),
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
            MathTex(
                r"\frac{\partial}{\partial\zeta_0}\frac{1}{\zeta-\zeta_0}"
                r"=\frac{1}{(\zeta-\zeta_0)^2},\qquad n\ge 1",
                font_size=31,
            ),
        )
        explanation = self.note("导数阶数比对应的分母幂次少一")
        self.add(diagram, point)
        self.play_beat("derivative", FadeIn(title), FadeIn(general), FadeIn(explanation))

        fixed_point = self.interior_point(r"\zeta_0=1", y=0.25)
        example = self.card(
            MathTex(r"f''(\zeta)=6\zeta,\qquad f''(1)=6", font_size=35),
            self.equation("derivative_example", font_size=42),
        )
        result = self.note("分母三次幂，代入二阶导数")
        self.play_beat(
            "derivative_example", FadeOut(point), FadeIn(fixed_point),
            FadeOut(general), FadeIn(example), FadeOut(explanation), FadeIn(result),
        )

        rows = VGroup()
        for index, caption in enumerate(("直接积分", "取函数值", "取二阶导数")):
            name = make_cn_label(caption, font_size=28, color=TEAL_A)
            equation = self.equation("recap", index, font_size=39)
            row = VGroup(name, equation).arrange(RIGHT, buff=0.52)
            equation.align_to(name, LEFT).shift(2.7 * RIGHT)
            rows.add(row)
        rows.arrange(DOWN, aligned_edge=LEFT, buff=0.37).move_to([2.48, 0.30, 0])
        recap_title = self.title("同一条围道，三种结果")
        self.play_beat(
            "recap", FadeOut(title), FadeIn(recap_title),
            FadeOut(example), FadeOut(result), FadeIn(rows),
        )
