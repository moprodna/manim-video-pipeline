"""复变函数流水线完整演示集（ep01_cauchy_demo）。

集成 4 项源码级核心可视化范式：
1. 三层景深复平面网格（主网格 + 坐标轴 + 局部超细微网格）
2. 对数压缩手工向量场（f(z) = z^2）
3. 抽帧留影的切向量/法向量路径采样器 + 散度/旋度微元格林公式演示
4. 2D 矢量布尔差集（CSG Union/Difference）驱动的多孔洞双割线拓扑手术
"""

from __future__ import annotations

import numpy as np
from manim import (
    DOWN,
    LEFT,
    PI,
    RIGHT,
    TAU,
    UP,
    AnimationGroup,
    Create,
    FadeIn,
    FadeOut,
    MathTex,
    ParametricFunction,
    ReplacementTransform,
    Rotate,
    Uncreate,
    VGroup,
    Write,
    linear,
    rush_from,
)

from core.math_viz import (
    BranchCutBridgeSpec,
    CsgBranchCutRig,
    PathSamplingRig,
    build_curl_micro_cell,
    build_divergence_micro_cell,
    build_log_vector_field,
    make_singularity_mark,
    zb,
)
from core.synced_scene import SyncedMathScene
from core.theme import (
    PALETTE,
    Z,
    build_three_layer_grid,
    make_cn_label,
    make_formula_card,
    make_spotlight,
)


class VectorFieldCauchyScene(SyncedMathScene):
    """第一幕：三层网格对数向量场 + 切/法向抽帧留影 + 内部微元散度/旋度归零。"""

    episode_id = "ep01_cauchy_demo"

    def construct(self) -> None:
        # 2x 宽幅画布（可视区约 x∈[-14.2, 14.2], y∈[-8, 8]），预留上下安全字幕区
        self.camera.frame.scale(2.0)

        grid_group, *_ = build_three_layer_grid(
            x_range=(-15, 15),
            y_range=(-9, 9),
            fine_range=((-7, 7), (-5, 5)),
            fine_step=0.25,
            coord_font_size=24,
        )
        self.add(grid_group)

        # f(z) = z^2 = (x^2 - y^2) + i(2xy)
        def func_z2(pos: np.ndarray) -> np.ndarray:
            return np.array([pos[0] ** 2 - pos[1] ** 2, 2 * pos[0] * pos[1]])

        field = build_log_vector_field(
            func_z2,
            x_range=(-13, 14, 2),
            y_range=(-7, 8, 2),
            color=PALETTE.VECTOR_FIELD,
            scale=0.58,
        )

        # 右上角安全区（避开顶部 10% 注释条，y 落在 ~4.2）放置映射公式卡片
        tex_map = MathTex("u+vi", "=", "f(", "x+yi", ")", font_size=68)
        tex_z2 = MathTex(r"f(z) = z^2", font_size=60, color=PALETTE.VECTOR_FIELD)
        tex_z2.next_to(tex_map, DOWN, buff=0.35)
        card_map, _, _ = make_formula_card(tex_map, tex_z2, buff=0.32)
        card_map.move_to(zb(7.8, 3.8))

        spot_in = make_spotlight(tex_map[3], color=PALETTE.HIGHLIGHT)
        spot_out = make_spotlight(tex_map[0], color=PALETTE.HIGHLIGHT)

        # Beat 1：构建对数压缩向量场与激光笔焦点移动
        self.play_beat(
            "b01_grid_field",
            Create(field, lag_ratio=0.015),
            FadeIn(card_map),
            Create(spot_in),
            anim_run_time=2.4,
            breath_time=0.8,
            note="对数向量场与映射卡片落定",
        )
        self.play(ReplacementTransform(spot_in, spot_out), run_time=0.6)
        self.play(FadeOut(spot_out), run_time=0.3)

        # 左侧平滑非对称闭合积分路径 l（完全位于左半安全区 x∈[-10, 1], y∈[-4.5, 4.5]）
        def path_func(t: float) -> np.ndarray:
            x = -4.2 + 3.6 * np.cos(t) + 0.65 * np.sin(2 * t)
            y = 0.2 + 3.2 * np.sin(t) + 0.45 * np.cos(2 * t)
            return np.array([x, y, 0.0])

        closed_path = ParametricFunction(
            path_func,
            t_range=(0, TAU),
            color=PALETTE.PATH_MAIN,
            stroke_width=7.0,
        ).set_z_index(Z.PATH)

        eq_split = MathTex(
            r"\oint_l f(z)\,\mathrm{d}z =",
            r"\oint_l (u\,\mathrm{d}x - v\,\mathrm{d}y)",
            r"+ i",
            r"\oint_l (v\,\mathrm{d}x + u\,\mathrm{d}y)",
            font_size=46,
        )
        eq_split[1].set_color(PALETTE.NORMAL)
        eq_split[3].set_color(PALETTE.TANGENT)
        card_split, _, _ = make_formula_card(eq_split, buff=0.28)
        card_split.move_to(zb(5.2, -1.8))

        # 减弱向量场不透明度，突出闭合路径与切/法向采样
        rig = PathSamplingRig(path_func, t_start=0.0, vector_len=1.0, sample_stride=0.48)
        self.play(
            field.animate.set_opacity(0.32),
            Create(closed_path),
            FadeIn(card_split),
            run_time=1.0,
        )

        # 沿路径扫过一圈：橙色外法向留影 + 黄色切向留影
        self.add(rig.dot, rig.nor_vec, rig.nor_trail, rig.tan_vec, rig.tan_trail)
        rig.attach_normal_sampling()
        rig.attach_tangent_sampling()
        self.play_beat(
            "b02_sampling",
            rig.t.animate.set_value(TAU),
            anim_run_time=2.8,
            breath_time=0.9,
            rate_func=linear,
            note="法向（橙）与切向（黄）沿闭合路径留影完成",
        )
        rig.clear_updaters()

        # Beat 3：在闭合曲线内部批量演示散度微元（橙）与旋度微元（黄），归零得出柯西积分定理
        interior_pts = [
            zb(-5.8, 1.5),
            zb(-3.5, 1.8),
            zb(-6.0, -0.8),
            zb(-4.0, -0.3),
            zb(-2.2, 0.2),
            zb(-3.8, -2.0),
        ]
        div_cells = VGroup(*[build_divergence_micro_cell(p, radius=0.5) for p in interior_pts])
        curl_cells = VGroup(*[build_curl_micro_cell(p, radius=0.42) for p in interior_pts])

        eq_zero = MathTex(r"\oint_l f(z)\,\mathrm{d}z = 0", font_size=64, color=PALETTE.HIGHLIGHT)
        eq_prim = MathTex(r"\frac{\mathrm{d}}{\mathrm{d}z}F(z) = f(z)", font_size=52)
        eq_prim.next_to(eq_zero, DOWN, buff=0.35)
        card_zero, _, _ = make_formula_card(eq_zero, eq_prim, buff=0.35, border_color=PALETTE.HIGHLIGHT)
        card_zero.move_to(zb(6.8, -1.6))

        self.play(
            FadeOut(rig.dot),
            FadeOut(rig.nor_vec),
            FadeOut(rig.tan_vec),
            FadeOut(rig.nor_trail),
            FadeOut(rig.tan_trail),
            run_time=0.5,
        )
        self.play(
            AnimationGroup(*[Create(c) for c in div_cells], lag_ratio=0.06),
            AnimationGroup(*[Create(c) for c in curl_cells], lag_ratio=0.06),
            run_time=0.9,
        )
        self.play_beat(
            "b03_green_zero",
            AnimationGroup(*[Rotate(c, angle=TAU) for c in curl_cells]),
            AnimationGroup(*[Uncreate(c) for c in div_cells]),
            ReplacementTransform(card_split, card_zero),
            anim_run_time=2.2,
            breath_time=1.3,
            note="微元抵消归零，得出柯西积分定理与原函数结论",
        )


class BranchCutResidueScene(SyncedMathScene):
    """第二幕：CSG 2D 布尔割线拓扑手术（圆/方/三角三奇点）→ 留数本质结论。"""

    episode_id = "ep01_cauchy_demo"

    def construct(self) -> None:
        self.camera.frame.scale(2.0)

        grid_group, *_ = build_three_layer_grid(
            x_range=(-15, 15),
            y_range=(-9, 9),
            fine_range=((-11, 2), (-5, 5)),
            fine_step=0.25,
            coord_font_size=24,
        )
        self.add(grid_group)

        # 左侧不规则闭合大围道（留出右侧空间给公式阶梯，做到左图右表稳定锚定）
        def outer_func(t: float) -> np.ndarray:
            x = -5.4 + 4.4 * np.cos(t) + 0.7 * np.cos(2 * t)
            y = 0.2 + 4.1 * np.sin(t) + 0.55 * np.sin(2 * t)
            return np.array([x, y, 0.0])

        outer_path = ParametricFunction(
            outer_func,
            t_range=(0, TAU),
            color=PALETTE.PATH_MAIN,
            stroke_width=6.0,
        ).set_z_index(Z.PATH)

        # 三个奇点位置与红色 × 标注
        p_a = zb(-4.2, 2.3)
        p_b = zb(-7.2, -0.3)
        p_c = zb(-4.6, -2.0)
        marks = VGroup(
            make_singularity_mark(p_a, label="a"),
            make_singularity_mark(p_b, label="b"),
            make_singularity_mark(p_c, label="c"),
        )

        # 三条连接到外围道之外的矩形割线桥
        bridges = [
            BranchCutBridgeSpec(center=zb(-1.8, 2.3), length=5.0, vertical=False),
            BranchCutBridgeSpec(center=zb(-9.5, -0.3), length=4.6, vertical=False),
            BranchCutBridgeSpec(center=zb(-4.6, -4.1), length=4.2, vertical=True),
        ]
        rig = CsgBranchCutRig(
            outer_path=outer_path,
            singularity_positions=[p_a, p_b, p_c],
            bridges=bridges,
            initial_gap=0.48,
        )

        # 右侧标题标签
        lbl_multi = make_cn_label("多连通域：三个孤立奇点", font_size=44, color=PALETTE.TEXT_PRIMARY)
        card_title, _, _ = make_formula_card(lbl_multi, buff=0.26)
        card_title.move_to(zb(6.6, 4.1))

        # Beat 4：展示外围道、三奇点与圆/方/三角异形小回路
        self.play_beat(
            "b04_singularities",
            Create(outer_path),
            FadeIn(marks),
            Create(rig.inner_loops_green),
            FadeIn(card_title),
            anim_run_time=2.2,
            breath_time=0.9,
            note="展示三个孤立奇点与三种异形小回路",
        )

        # Beat 5：核心 CSG 布尔割线手术——切开双割线并实时收窄至 0.002 重合抵消
        eq_decomp = MathTex(
            r"\oint_l f(z)\,\mathrm{d}z = \sum_{k=1}^{3} \oint_{l_k} f(z)\,\mathrm{d}z",
            font_size=54,
        )
        card_decomp, _, _ = make_formula_card(eq_decomp, buff=0.32)
        card_decomp.move_to(zb(6.6, 1.4))

        self.play(
            FadeOut(outer_path),
            FadeOut(rig.inner_loops_green),
            Create(rig.cut_contour),
            run_time=1.0,
        )
        rig.attach_shrink_updater()
        self.play_beat(
            "b05_csg_cut",
            rig.gap.animate.set_value(0.002),
            FadeIn(card_decomp),
            anim_run_time=3.2,
            breath_time=1.0,
            rate_func=rush_from,
            note="CSG 布尔割线从 0.48 收窄至 0.002 重合抵消",
        )
        rig.detach_shrink_updater()

        # 割线抵消后，恢复清晰的紫色外围道与绿色三小圈对照
        self.play(
            FadeOut(rig.cut_contour),
            FadeIn(outer_path),
            FadeIn(rig.inner_loops_green),
            run_time=0.6,
        )

        # Beat 6：极坐标引理与留数核心结论卡片（避开底部 13% 安全字幕区，y ≈ -2.6）
        eq_lemma = MathTex(
            r"\oint_l (z-a)^n\,\mathrm{d}z = \begin{cases} 0 & n \neq -1 \\ 2\pi i & n = -1 \end{cases}",
            font_size=46,
        )
        eq_res = MathTex(
            r"\oint_l g(z)\,\mathrm{d}z = 2\pi i\, ",
            r"c_{-1}",
            font_size=56,
        )
        eq_res[1].set_color(PALETTE.HIGHLIGHT)
        eq_res.next_to(eq_lemma, DOWN, buff=0.4)

        card_res, _, _ = make_formula_card(eq_lemma, eq_res, buff=0.32, border_color=PALETTE.HIGHLIGHT)
        card_res.move_to(zb(6.6, -2.5))
        spot_res = make_spotlight(eq_res[1], color=PALETTE.ALERT, buff=0.14)

        self.play_beat(
            "b06_residue_core",
            Write(card_res),
            Create(spot_res),
            anim_run_time=2.4,
            breath_time=1.4,
            note="极坐标幂次引理与留数 c_{-1} 高亮收尾",
        )
