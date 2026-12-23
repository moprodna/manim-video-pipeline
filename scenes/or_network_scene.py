"""Keyword-timed, two-sentence network diagrams for the guided seventh question."""
from __future__ import annotations

import json

import numpy as np
from manim import ImageMobject, Line, RoundedRectangle, ShowPassingFlash
from PIL import Image

from core.hybrid_board import (
    BOARD_UNIT, HybridBoardScene, build_board_highlights, make_reveal_mask,
    px_to_scene, rect_center,
)
from core.motion import draw_at, leave, timing
from core.theme import apply_theme


def cover(spot, plate, previous):
    """Keep the last number in place until the narrator gives its replacement."""
    rect = spot["rect"]
    if "from" in spot or spot.get("previous"):
        source = previous if spot.get("previous") else plate
        x, y = spot.get("from", rect[:2])
        w, h = rect[2:]
        patch = ImageMobject(source[y:y+h, x:x+w].copy())
        patch.height = h * BOARD_UNIT
        return patch.move_to(rect_center(rect))
    return make_reveal_mask(rect)


class NetworkLesson(HybridBoardScene):
    def cue_effects(self, beat, layout, masks):
        bid = beat["id"]
        seconds = self.get_beat_duration(bid)
        effects = []
        for name, word in beat["sync"].items():
            if name in layout["paths"]:
                a, b = layout["paths"][name]
                path = Line(px_to_scene(*a), px_to_scene(*b), color="#FFF1B0", stroke_width=7)
                window = self.word_window(bid, word, span=0.76 / seconds, portion=1)
                effects.append(ShowPassingFlash(path, time_width=0.34, rate_func=timing(*window)))
                continue

            if name in masks:
                start, end = self.word_window(bid, word, span=0.24 / seconds, portion=1)
                effects.append(leave(masks[name], start=start, end=end))
            spot = layout["spots"][name]
            if spot.get("highlight"):
                rect = spot["rect"]
                box = RoundedRectangle(
                    width=rect[2] * BOARD_UNIT, height=rect[3] * BOARD_UNIT,
                    corner_radius=0.06, color="#FFDA89", stroke_width=2.7,
                ).move_to(rect_center(rect)).set_z_index(15)
                effects.append(draw_at(self, bid, word, box, span=0.42 / seconds, portion=1))
        return effects

    def construct(self):
        apply_theme(self, "slate_2026")
        self.episode_id = self.spec["episode_id"]
        boards = self._resolve_boards_dir()
        layouts = json.loads((boards / "layout.json").read_text(encoding="utf-8"))
        scene = next(sc for sc in self.spec["scenes"] if sc["class_name"] == type(self).__name__)
        beats = scene["beats"]
        previous = None
        for first, second in zip(beats[::2], beats[1::2], strict=True):
            key = first["board"]
            assert key == second["board"]
            self.clear()
            with Image.open(boards / f"{key}.png") as source:
                plate = np.asarray(source.convert("RGBA"))
            self.camera.set_background(plate)
            layout = layouts[key]
            masks = {}
            for name in first["sync"] | second["sync"]:
                spot = layout["spots"].get(name)
                if spot and not spot.get("visible"):
                    mask = cover(spot, plate, previous)
                    # The lower row stays hidden while we explain the original delivery.
                    if name == "row":
                        mask.set_z_index(5)
                    self.add(mask)
                    masks[name] = mask
            effects = build_board_highlights(layout, {})
            for beat in (first, second):
                effects.extend(self.cue_effects(beat, layout, masks))
                self.narrate(beat["id"], *effects, portion=1, pause=beat["breath_time"], note=key)
                effects = []
            previous = plate


for index in range(8):
    name = f"Lesson{index:02}"
    globals()[name] = type(name, (NetworkLesson,), {"__module__": __name__})
