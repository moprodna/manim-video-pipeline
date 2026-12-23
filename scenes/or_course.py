"""Render the course on the Manim beat clock, with one continuous encoder per chapter."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

import av
import numpy as np
import yaml
from manim import (Create, FadeOut, Line, MovingCamera, Rectangle, RoundedRectangle,
                   Succession, tempconfig)
from manim.renderer.cairo_renderer import CairoRenderer
from manim.scene.scene_file_writer import SceneFileWriter
from PIL import Image

from core.synced_scene import SyncedMathScene
from core.theme import SLATE_2026
from pipeline.composer import build_synced_audio_track
from pipeline.env_bootstrap import ensure_ffmpeg
from pipeline.tts_engine import generate_subtitles_and_chapters
from pipeline.visual_qa import run_visual_qa
from scenes.or_course_script import BASE, SUBTITLE_FILTER

FPS = 60
UNIT = 8 / 1080


class ChapterWriter(SceneFileWriter):
    """Keep one stream open so paused boards only require one RGBA to YUV conversion."""

    def begin_animation(self, allow_write=False, **kwargs):
        if not hasattr(self, "output"):
            self.movie_file_path.parent.mkdir(parents=True, exist_ok=True)
            self.output = av.open(str(self.movie_file_path.with_suffix(".part.mp4")), "w")
            self.track = self.output.add_stream("libx264", rate=FPS, options={
                "crf": "13", "preset": "ultrafast", "threads": "6", "g": "120",
            })
            self.track.width = 1920
            self.track.height = 1080
            self.track.pix_fmt = "yuv420p"
            self.index = 0

    def write_frame(self, pixels, *, repeat=1):
        frame = av.VideoFrame.from_ndarray(pixels, format="rgba").reformat(format="yuv420p")
        for _ in range(repeat):
            frame.pts = self.index
            self.index += 1
            self.output.mux(self.track.encode(frame))

    def end_animation(self, allow_write=False):
        # Chapter boundaries, not individual plays, close the encoder.
        pass

    def finish(self):
        self.output.mux(self.track.encode())
        self.output.close()
        self.movie_file_path.with_suffix(".part.mp4").replace(self.movie_file_path)


def point(x, y):
    return np.array([(x - 960) * UNIT, (540 - y) * UNIT, 0])


def center(rect):
    x, y, w, h = rect
    return point(x + w / 2, y + h / 2)


def cover(rect):
    return Rectangle(width=(rect[2]+12)*UNIT, height=(rect[3]+12)*UNIT,
                     stroke_width=0, fill_color=SLATE_2026.BG, fill_opacity=1).move_to(center(rect))


def highlight(layout, previous):
    """Trace the closed route, newly reached arcs or selected cells of this step."""
    if layout.get("trace"):
        from manim import ShowPassingFlash
        strokes = [ShowPassingFlash(Line(point(*a), point(*b), color="#FFFFDE", stroke_width=8),
                                    time_width=.36) for a, b in layout["trace"]]
        return [Succession(*strokes)]
    route = layout["route"]
    if len(route) > 2:
        # Use the gutter beside the 59px circle and below the +/- marks.
        anchors = [point(x + w / 2 + 37, y + h - 7) for x, y, w, h in route]
        return [Succession(*(Create(Line(a, b, stroke_width=2.8, color="#83E2D0"))
                             for a, b in zip(anchors, anchors[1:] + anchors[:1])))]
    arcs = [arc for arc in layout["arcs"] if arc not in previous.get("arcs", [])]
    if arcs:
        # A moving accent follows each new edge in its traversal direction.
        from manim import ShowPassingFlash
        return [ShowPassingFlash(Line(point(*a), point(*b), color="#FFF1B0", stroke_width=7),
                                 time_width=.28) for a, b in arcs]
    focus = [r for r in layout["target"] if r not in previous.get("target", [])]
    if not focus and len(layout["target"]) == 1:
        focus = layout["target"]
    if len(focus) > 4:
        return []
    frames = []
    for rect in focus:
        w, h = rect[2:]
        width = max(w - 5, 34)
        height = max(h - 5, 34)
        box = RoundedRectangle(width=width*UNIT, height=height*UNIT, corner_radius=0.06,
                               stroke_width=2.7, color="#FFDA89").move_to(center(rect))
        frames.append(Create(box))
    return frames


class CourseLesson(SyncedMathScene):
    def construct(self):
        root = Path(os.environ["MVP_DURATIONS_JSON"]).parent.parent
        spec = yaml.safe_load((root / "spec.yaml").read_text(encoding="utf-8"))
        boards = root / spec.get("board_dir", "../boards")
        self.episode_id = spec["episode_id"]
        lessons = {s["class_name"]: s["beats"] for s in spec["scenes"]}
        beats = lessons[type(self).__name__]
        sizes = json.loads((boards / "layout.json").read_text(encoding="utf-8"))
        previous = {}
        active = None
        hint = None
        for i, beat in enumerate(beats):
            key = beat["board"]
            last = i == len(beats) - 1
            next_board = last or key != beats[i+1]["board"]
            effects = []
            if key != active:
                self.clear()
                with Image.open(boards / f"{key}.png") as plate:
                    self.camera.set_background(np.asarray(plate.convert("RGBA")))
                size = sizes[key]
                effects = highlight(size, previous)
                equation = cover(size["eq"])
                self.add(equation)
                effects.append(FadeOut(equation))
                if not next_board and size["hint"][2]:
                    hint = cover(size["hint"])
                    self.add(hint)
                previous = size
                active = key
            elif hint is not None and next_board:
                effects = [FadeOut(hint)]
                hint = None
            breath = 1.0 if last else (.56 if next_board else .20)
            duration = 1.25 if previous["route"] else .65
            if not next_board and previous.get("trace"):
                duration = min(.75 * len(previous["trace"]), self.get_beat_duration(beat["id"]) * .85)
            self.play_beat(beat["id"], *effects, anim_run_time=duration,
                           breath_time=beat.get("pause", breath), note=key)


# These names are shared with the spec and discoverable by Manim's normal scene loader.
for uid in range(39):
    name = f"Lesson{uid:02}"
    globals()[name] = type(name, (CourseLesson,), {"__module__": __name__})


def render(root, spec):
    timeline_file = root / "frames/timeline.json"
    os.environ["MVP_DURATIONS_JSON"] = str((root / "audio/durations.json").resolve())
    os.environ["MVP_TIMELINE_JSON"] = str(timeline_file.resolve())
    audio = json.loads(Path(os.environ["MVP_DURATIONS_JSON"]).read_text(encoding="utf-8"))
    assert list(audio["beats"]) == [b["id"] for s in spec["scenes"] for b in s["beats"]]
    scene_files = {}
    with tempconfig(dict(pixel_width=1920, pixel_height=1080, frame_rate=FPS, disable_caching=True,
                         media_dir=str(root.resolve() / "manim_media"), progress_bar="none", verbosity="ERROR")):
        for scene in spec["scenes"]:
            name = scene["class_name"]
            print(root.name, name, scene["chapter_title"], flush=True)
            renderer = CairoRenderer(camera_class=MovingCamera, file_writer_class=ChapterWriter)
            obj = globals()[name](renderer=renderer)
            obj.render()
            scene_files[name] = str(renderer.file_writer.movie_file_path)
    (root / "video").mkdir(exist_ok=True)
    (root / "video/rendered_scenes.json").write_text(json.dumps(scene_files, indent=2), encoding="utf-8")


def assemble(root, spec, timeline, videos, encoder, *, sound=None):
    """Stream-copy the identical chapter encodings and burn the two subtitle tracks."""
    ffmpeg = ensure_ffmpeg()
    video = root / "video"
    generate_subtitles_and_chapters(spec, timeline, root / "subtitles")
    if sound is None:
        sound = build_synced_audio_track(spec, timeline, root / "audio", video / "synced_voice.m4a", ffmpeg)
    names = [v.resolve().as_posix() for v in videos.values()]
    (video / "concat_list.txt").write_text("".join(f"file '{f}'\n" for f in names), encoding="utf-8")
    command = [ffmpeg, "-v", "error", "-nostdin", "-y"]
    master = video / "master_clean.mp4"
    subprocess.run([*command, "-f", "concat", "-safe", "0", "-i", str(video / "concat_list.txt"),
                    "-i", str(sound), "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", str(master)], check=True)
    burn_captions(root, encoder)


def burn_captions(root, encoder):
    command = [ensure_ffmpeg(), "-v", "error", "-nostdin", "-y"]
    video = root / "video"
    opts = ["-c:v", "libx264", "-crf", "17", "-preset", "veryfast"]
    if encoder == "nvenc":
        opts = ["-c:v", "h264_nvenc", "-preset", "p3", "-rc", "constqp", "-qp", "16"]
    subprocess.run([*command, "-i", "video/master_clean.mp4", "-vf", SUBTITLE_FILTER,
                    *opts, "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
                    "video/final.part.mp4"], cwd=root, check=True)
    (video / "final.part.mp4").replace(video / "final.mp4")


def build(n, args, *, root=None):
    if root is None:
        root = BASE / f"{n:02}"
    spec = yaml.safe_load((root / "spec.yaml").read_text(encoding="utf-8"))
    if args.stage in ("all", "render"):
        render(root, spec)
    timeline = json.loads((root / "frames/timeline.json").read_text(encoding="utf-8"))
    names = json.loads((root / "video/rendered_scenes.json").read_text(encoding="utf-8"))
    videos = {s["class_name"]: Path(names[s["class_name"]]) for s in spec["scenes"]}
    for name, path in videos.items():
        with av.open(str(path)) as source:
            frames = source.streams.video[0].frames
        assert abs(frames/FPS - timeline["scenes"][name]["total_duration"]) < .001
    if args.stage in ("all", "qa"):
        qa = run_visual_qa(spec, timeline, videos, root / "frames", root / "reports")
        print(n, "QA", qa["passed"], "/", qa["total_frames"], flush=True)
        assert qa["passed"] == sum(len(s["beats"]) for s in spec["scenes"])
    if args.stage in ("all", "compose"):
        assemble(root, spec, timeline, videos, args.encoder)
    if args.stage == "captions":
        burn_captions(root, args.encoder)
    print(n, "finished", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("topics", nargs="+", type=int)
    parser.add_argument("--stage", choices=("render", "qa", "compose", "captions", "all"), default="all")
    parser.add_argument("--encoder", choices=("cpu", "nvenc"), default="cpu")
    options = parser.parse_args()
    ensure_ffmpeg()
    for number in options.topics:
        build(number, options)
