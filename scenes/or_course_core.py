"""Collect the 19 core chapters in exam order, with sample-aligned sound and embedded chapter marks."""

import argparse
import json
import subprocess

import av
import yaml

from pipeline.env_bootstrap import ensure_ffmpeg
from pipeline.tts_engine import generate_subtitles_and_chapters
from scenes.or_course_script import BASE, SECTIONS, SUBTITLE_FILTER, TOPICS, TITLES

ROOT = BASE / "core"
FPS = 60


def read(file):
    return json.loads(file.read_text(encoding="utf-8"))


def collect():
    ROOT.mkdir(parents=True, exist_ok=True)
    spec = dict(episode_id="or_course/core", scenes=[])
    timeline = {"scenes": {}}
    metadata = [";FFMETADATA1", "title=运筹学 · 19 道核心母题"]
    paths = []
    durations = []
    total = 0
    for number, (core, _) in enumerate(SECTIONS, 1):
        root = BASE / f"{number:02}"
        script = yaml.safe_load((root / "spec.yaml").read_text(encoding="utf-8"))
        data = read(root / "frames/timeline.json")["scenes"]
        start = total
        for uid, scene in zip(core, script["scenes"][:len(core)], strict=True):
            name = scene["class_name"]
            assert name == f"Lesson{uid:02}"
            record = data[name]
            video = next((root / "manim_media").rglob(name + ".mp4"))
            with av.open(str(video)) as container:
                frames = container.streams.video[0].frames
            assert frames == round(record["total_duration"] * FPS)
            paths.append(f"file '{video.resolve().as_posix()}'")
            paths.append(f"duration {frames / FPS:.8f}")
            title = TOPICS[number - 1] + " · " + TITLES[uid]
            metadata.extend(["[CHAPTER]", f"TIMEBASE=1/{FPS}", f"START={total}",
                             f"END={total + frames}", "title=" + title])
            total += frames
            scene["chapter_title"] = title
            spec["scenes"].append(scene)
            record["total_duration"] = frames / FPS
            timeline["scenes"][name] = record
        durations.append(total - start)
    (ROOT / "concat.txt").write_text("\n".join(paths) + "\n", encoding="utf-8")
    (ROOT / "chapters.ffmeta").write_text("\n".join(metadata) + "\n", encoding="utf-8")
    generate_subtitles_and_chapters(spec, timeline, ROOT / "subtitles")
    print("chapters", len(spec["scenes"]), "frames", total, "seconds", total / FPS, flush=True)
    return durations


def encode(encoder):
    args = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17"]
    if encoder == "nvenc":
        args = ["-c:v", "h264_nvenc", "-preset", "p3", "-rc", "constqp", "-qp", "16"]
    subprocess.run([ensure_ffmpeg(), "-v", "error", "-nostdin", "-y", "-f", "concat",
                    "-safe", "0", "-i", "concat.txt", "-vf", SUBTITLE_FILTER,
                    *args, "-pix_fmt", "yuv420p", "-an", "silent.part.mp4"], cwd=ROOT, check=True)
    (ROOT / "silent.part.mp4").replace(ROOT / "silent.mp4")


def mux(durations):
    audio = []
    filters = []
    with av.open(str(ROOT / "silent.mp4")) as container:
        assert container.streams.video[0].frames == sum(durations)
    for n, frames in enumerate(durations, 1):
        track = BASE / f"{n:02}/video/synced_voice.m4a"
        with av.open(str(track)) as container:
            stream = container.streams.audio[0]
            assert stream.rate == 48000 and stream.duration * stream.time_base > frames / FPS
        audio.extend(["-i", str(track.resolve())])
        filters.append(f"[{n+1}:a]atrim=end_sample={frames*800},asetpts=PTS-STARTPTS[a{n}]")
    labels = "".join(f"[a{n}]" for n in range(1, len(durations) + 1))
    filters.append(f"{labels}concat=n={len(durations)}:v=0:a=1[mix]")
    subprocess.run([ensure_ffmpeg(), "-v", "error", "-nostdin", "-y", "-i", "silent.mp4",
                    "-f", "ffmetadata", "-i", "chapters.ffmeta", *audio, "-filter_complex", ";".join(filters),
                    "-map", "0:v", "-map", "[mix]", "-map_metadata", "1", "-map_chapters", "1",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                    "final.part.mp4"], cwd=ROOT, check=True)
    (ROOT / "final.part.mp4").replace(ROOT / "final.mp4")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("encode", "mux", "all"), default="all")
    parser.add_argument("--encoder", choices=("nvenc", "cpu"), default="cpu")
    options = parser.parse_args()
    durations = collect()
    if options.stage in ("encode", "all"):
        encode(options.encoder)
    if options.stage in ("mux", "all"):
        mux(durations)
