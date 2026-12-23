"""通用 HTML/Playwright 混合板书场景引擎（v0.4 升级：支持 6 种布局与思考暂停倒计时条）。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from manim import (
    LEFT,
    Create,
    FadeOut,
    Line,
    Rectangle,
    RoundedRectangle,
    ShowPassingFlash,
    Succession,
    linear,
)
from PIL import Image

from core.synced_scene import SyncedMathScene
from core.theme import SLATE_2026

BOARD_UNIT = 8.0 / 1080.0


def px_to_scene(x: float, y: float) -> np.ndarray:
    """将 1920x1080 像素坐标换算为默认 16:9 Manim 世界坐标。"""
    return np.array([(x - 960.0) * BOARD_UNIT, (540.0 - y) * BOARD_UNIT, 0.0])


def rect_center(rect: List[float]) -> np.ndarray:
    x, y, w, h = rect
    return px_to_scene(x + w / 2.0, y + h / 2.0)


def make_reveal_mask(rect: List[float], bg_color: str = SLATE_2026.BG) -> Rectangle:
    """生成覆盖指定像素区域的背景同色遮罩，配合 FadeOut 实现干净的文字/公式揭晓。"""
    return Rectangle(
        width=(rect[2] + 12) * BOARD_UNIT,
        height=(rect[3] + 12) * BOARD_UNIT,
        stroke_width=0,
        fill_color=bg_color,
        fill_opacity=1.0,
    ).move_to(rect_center(rect))


def build_board_highlights(layout: Dict[str, Any], previous: Dict[str, Any]) -> List[Any]:
    """按 DOM layout.json 自动生成回路折线、有向弧闪光或重点单元格金框。"""
    route = layout.get("route") or []
    if len(route) > 2:
        anchors = [px_to_scene(x + w / 2.0 + 37, y + h - 7) for x, y, w, h in route]
        return [
            Succession(
                *(
                    Create(Line(a, b, stroke_width=2.8, color="#83E2D0"))
                    for a, b in zip(anchors, anchors[1:] + anchors[:1])
                )
            )
        ]

    arcs = [arc for arc in (layout.get("arcs") or []) if arc not in previous.get("arcs", [])]
    if arcs:
        return [
            ShowPassingFlash(
                Line(px_to_scene(*a), px_to_scene(*b), color="#FFF1B0", stroke_width=7.0),
                time_width=0.28,
            )
            for a, b in arcs
        ]

    targets = layout.get("target") or []
    focus = [r for r in targets if r not in previous.get("target", [])]
    if not focus and len(targets) == 1:
        focus = targets
    if len(focus) > 4:
        return []

    frames = []
    for rect in focus:
        w, h = rect[2], rect[3]
        box = RoundedRectangle(
            width=max(w - 5, 34) * BOARD_UNIT,
            height=max(h - 5, 34) * BOARD_UNIT,
            corner_radius=0.06,
            stroke_width=2.7,
            color="#FFDA89",
        ).move_to(rect_center(rect))
        frames.append(Create(box))
    return frames


class HybridBoardScene(SyncedMathScene):
    """通用混合板书场景基类：支持 6 种布局底板 + 自动遮罩揭晓 + 思考暂停实时倒计时进度条。"""

    boards_dir_env: str = "MVP_BOARDS_DIR"
    bg_color: str = SLATE_2026.BG

    def _resolve_boards_dir(self) -> Path:
        env_dir = os.environ.get(self.boards_dir_env, "")
        if env_dir:
            return Path(env_dir)
        cfg_dir = self.spec.get("boards_dir")
        if cfg_dir:
            p = Path(cfg_dir)
            return p if p.is_absolute() else Path(__file__).resolve().parents[1] / p
        dur_env = os.environ.get("MVP_DURATIONS_JSON", "")
        if dur_env:
            return Path(dur_env).parent.parent / "boards"
        return Path(__file__).resolve().parents[1] / "build" / self.episode_id / "boards"

    def construct(self) -> None:
        boards_dir = self._resolve_boards_dir()
        layout_path = boards_dir / "layout.json"
        if not layout_path.exists():
            raise FileNotFoundError(f"找不到混合板书布局文件 `{layout_path}`，请先执行 `mvp boards`。")

        layouts: Dict[str, Any] = json.loads(layout_path.read_text(encoding="utf-8"))
        scene_beats = next(
            (sc.get("beats", []) for sc in self.spec.get("scenes", []) if sc.get("class_name") == type(self).__name__),
            [],
        )
        if not scene_beats:
            raise ValueError(f"在 Spec 中未找到场景 `{type(self).__name__}` 对应的 beats。")

        previous: Dict[str, Any] = {}
        active_board: str | None = None
        pending_hint: Rectangle | None = None

        for idx, beat in enumerate(scene_beats):
            key = beat["board"]
            is_last = idx == len(scene_beats) - 1
            switching_next = is_last or key != scene_beats[idx + 1]["board"]
            effects: List[Any] = []
            countdown_bar: RoundedRectangle | None = None
            countdown_left = None

            if key != active_board:
                self.clear()
                plate_path = boards_dir / f"{key}.png"
                with Image.open(plate_path) as plate:
                    self.camera.set_background(np.asarray(plate.convert("RGBA")))
                size = layouts[key]
                effects = build_board_highlights(size, previous)

                eq_rect = size.get("eq")
                if eq_rect and eq_rect[2] > 0 and eq_rect[3] > 0:
                    eq_mask = make_reveal_mask(eq_rect, bg_color=self.bg_color)
                    self.add(eq_mask)
                    effects.append(FadeOut(eq_mask))

                hint_rect = size.get("hint")
                pending_hint = None
                if not switching_next and hint_rect and hint_rect[2] > 0 and hint_rect[3] > 0:
                    pending_hint = make_reveal_mask(hint_rect, bg_color=self.bg_color)
                    self.add(pending_hint)

                # pause_challenge 思考卡：在预留槽位叠加真实倒计时进度条
                cd_rect = size.get("countdown")
                if cd_rect and cd_rect[2] > 20 and cd_rect[3] > 4:
                    bar_w = cd_rect[2] * BOARD_UNIT
                    bar_h = max(cd_rect[3] * BOARD_UNIT * 0.72, 0.08)
                    countdown_bar = RoundedRectangle(
                        width=bar_w,
                        height=bar_h,
                        corner_radius=bar_h / 2.0,
                        stroke_width=0,
                        fill_color=SLATE_2026.ACCENT_GOLD,
                        fill_opacity=0.92,
                    ).move_to(rect_center(cd_rect))
                    countdown_left = countdown_bar.get_left()
                    self.add(countdown_bar)

                previous = size
                active_board = key
            elif pending_hint is not None and switching_next:
                effects = [FadeOut(pending_hint)]
                pending_hint = None

            pause_sec = float(beat.get("pause_seconds", 0.0))
            is_pause = (
                previous.get("layout") == "pause_challenge"
                or str(beat.get("stage", "")).lower() == "checkpoint"
                or pause_sec > 0
            )
            breath = float(beat.get("breath_time", 0.35 if is_pause else (1.0 if is_last else (0.56 if switching_next else 0.20))))
            run_time = 1.25 if previous.get("route") else 0.65

            self.play_beat(
                beat["id"],
                *effects,
                anim_run_time=run_time,
                breath_time=breath,
                note=key,
                check_geometry=False,
                pause_point=is_pause,
            )

            # 配音提问完毕后，执行平滑倒计时留白（视频里直观留出思考窗口）
            if countdown_bar is not None and countdown_left is not None:
                wait_dur = pause_sec if pause_sec > 0.2 else 3.5
                self.play(
                    countdown_bar.animate.stretch_to_fit_width(0.02, about_edge=LEFT).align_to(countdown_left, LEFT),
                    run_time=wait_dur,
                    rate_func=linear,
                )
