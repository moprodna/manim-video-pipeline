"""用三个正方形展示 3–4–5 直角三角形的面积关系。"""

import numpy as np
from manim import (
    BLUE_B, DOWN, GREEN_B, LEFT, RIGHT, UP, WHITE, YELLOW,
    Create, FadeIn, FadeOut, Line, MathTex, Polygon, RightAngle, VGroup,
)

from core.synced_scene import SyncedMathScene
from core.theme import make_cn_label, make_formula_card


class PythagorasSampleScene(SyncedMathScene):
    episode_id = "ep02_pythagoras_sample"

    def construct(self):
        origin = np.array([-3.9, -0.45, 0.0])
        horizontal = origin + 2.0 * RIGHT
        vertical = origin + 1.5 * UP

        square_four = Polygon(
            origin, horizontal, horizontal + 2 * DOWN, origin + 2 * DOWN,
            color=BLUE_B, fill_opacity=0.26,
        )
        square_three = Polygon(
            origin, vertical, vertical + 1.5 * LEFT, origin + 1.5 * LEFT,
            color=GREEN_B, fill_opacity=0.26,
        )
        outward = 1.5 * RIGHT + 2 * UP
        square_five = Polygon(
            horizontal, vertical, vertical + outward, horizontal + outward,
            color=YELLOW, fill_opacity=0.22,
        )

        triangle = Polygon(origin, horizontal, vertical, color=WHITE, stroke_width=4)
        triangle.set_z_index(2)
        corner = RightAngle(Line(origin, horizontal), Line(origin, vertical), length=0.23)
        corner.set_z_index(2)
        three = MathTex("3", color=GREEN_B, font_size=32)
        three.move_to(origin + 0.75 * UP + 0.21 * RIGHT)
        four = MathTex("4", color=BLUE_B, font_size=32)
        four.move_to(origin + RIGHT + 0.22 * UP)
        unknown = MathTex("?", color=YELLOW, font_size=35)
        unknown.move_to((horizontal + vertical) / 2 + 0.30 * UP + 0.22 * RIGHT)
        five = MathTex("5", color=YELLOW, font_size=35).move_to(unknown)
        side_labels = VGroup(three, four, unknown).set_z_index(3)
        five.set_z_index(3)

        area_three = MathTex("9", color=GREEN_B).move_to(square_three)
        area_four = MathTex("16", color=BLUE_B).move_to(square_four)
        area_five = MathTex("25", color=YELLOW).move_to(square_five)

        title = make_cn_label("勾股定理", font_size=50)
        prompt = make_cn_label("斜边有多长？", font_size=31)
        VGroup(title, prompt).arrange(DOWN, buff=0.28).move_to([3.0, 1.27, 0])

        leg_formulas = VGroup(
            MathTex("3^2=9", color=GREEN_B),
            MathTex("4^2=16", color=BLUE_B),
        ).arrange(DOWN, buff=0.28)
        leg_card, _, _ = make_formula_card(leg_formulas)
        leg_card.move_to([3.0, -0.55, 0])

        equation = MathTex("3^2", "+", "4^2", "=", "5^2", font_size=52)
        equation[0].set_color(GREEN_B)
        equation[2].set_color(BLUE_B)
        equation[4].set_color(YELLOW)
        area_equation = MathTex("9+16=25", font_size=36)
        result = VGroup(equation, area_equation).arrange(DOWN, buff=0.24)
        result_card, _, _ = make_formula_card(result)
        result_card.move_to(leg_card)
        answer = make_cn_label("斜边长 5", font_size=31, color=YELLOW).move_to(prompt)

        self.play_beat(
            "triangle", Create(triangle), Create(corner), FadeIn(side_labels),
            FadeIn(title), FadeIn(prompt),
        )
        self.play_beat(
            "leg_squares", Create(square_three), Create(square_four),
            FadeIn(area_three), FadeIn(area_four), FadeIn(leg_card),
        )
        self.play_beat(
            "hypotenuse", Create(square_five), FadeIn(area_five), FadeOut(unknown),
            FadeIn(five), FadeOut(leg_card), FadeIn(result_card), FadeOut(prompt),
            FadeIn(answer),
        )
