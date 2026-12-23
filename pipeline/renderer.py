"""多场景并行渲染调度器：支持 SingleStreamWriter 极速单流编码、NVENC 硬编与精确帧数核验。"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Tuple

import av

from core.writer import resolve_encoder
from pipeline.env_bootstrap import ensure_ffmpeg

QUALITY_SPECS: Dict[str, Tuple[int, int, int, str, str]] = {
    # key: (width, height, fps, manim_flag, quality_folder)
    "l": (854, 480, 15, "-ql", "480p15"),
    "m": (1280, 720, 30, "-qm", "720p30"),
    "h": (1920, 1080, 60, "-qh", "1080p60"),
    "k": (3840, 2160, 60, "-qk", "2160p60"),
}


def _render_single_scene_worker(job: Dict[str, Any]) -> Dict[str, Any]:
    """在独立子进程中渲染单个 Scene，写入专属 timeline 分片避免多进程写冲突。"""
    project_root = Path(job["project_root"])
    scene_file = Path(job["scene_file"])
    cls_name = job["class_name"]
    media_dir = Path(job["media_dir"])
    spec_path = Path(job["spec_path"])
    durations_path = Path(job["durations_path"])
    part_timeline = Path(job["part_timeline"])
    quality = job["quality"]
    breath_scale = job["breath_scale"]
    encoder = job["encoder"]
    fast_writer = job["fast_writer"]
    boards_dir = job.get("boards_dir", "")

    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

    os.environ["PYTHONPATH"] = f"{project_root}{os.pathsep}{os.environ.get('PYTHONPATH', '')}"
    os.environ["MVP_SPEC_PATH"] = str(spec_path)
    os.environ["MVP_DURATIONS_JSON"] = str(durations_path)
    os.environ["MVP_TIMELINE_JSON"] = str(part_timeline)
    os.environ["MVP_BREATH_SCALE"] = str(breath_scale)
    os.environ["MVP_ENCODER"] = str(encoder)
    if boards_dir:
        os.environ["MVP_BOARDS_DIR"] = str(boards_dir)

    ensure_ffmpeg()
    width, height, fps, q_flag, q_folder = QUALITY_SPECS[quality]

    if part_timeline.exists():
        part_timeline.unlink()

    if fast_writer:
        from manim import MovingCamera, tempconfig
        from manim.renderer.cairo_renderer import CairoRenderer

        from core.writer import SingleStreamWriter

        mod_name = f"_mvp_scene_{scene_file.stem}_{cls_name}"
        spec_loader = importlib.util.spec_from_file_location(mod_name, str(scene_file))
        if spec_loader is None or spec_loader.loader is None:
            raise ImportError(f"无法加载场景模块: {scene_file}")
        mod = importlib.util.module_from_spec(spec_loader)
        spec_loader.loader.exec_module(mod)
        scene_cls = getattr(mod, cls_name)

        scene_tex_dir = media_dir / "Tex" / cls_name
        scene_text_dir = media_dir / "texts" / cls_name
        scene_tex_dir.mkdir(parents=True, exist_ok=True)
        scene_text_dir.mkdir(parents=True, exist_ok=True)

        with tempconfig(
            {
                "pixel_width": width,
                "pixel_height": height,
                "frame_rate": fps,
                "disable_caching": True,
                "media_dir": str(media_dir),
                "tex_dir": str(scene_tex_dir),
                "text_dir": str(scene_text_dir),
                "output_file": cls_name,
                "progress_bar": "none",
                "verbosity": "ERROR",
            }
        ):
            renderer = CairoRenderer(camera_class=MovingCamera, file_writer_class=SingleStreamWriter)
            scene_obj = scene_cls(renderer=renderer)
            scene_obj.render()
            mp4_path = Path(renderer.file_writer.movie_file_path)
    else:
        env = os.environ.copy()
        cmd = [
            sys.executable,
            "-m",
            "manim",
            q_flag,
            "--media_dir",
            str(media_dir),
            str(scene_file),
            cls_name,
        ]
        proc = subprocess.run(cmd, env=env, cwd=str(project_root))
        if proc.returncode != 0:
            raise RuntimeError(f"Manim CLI 渲染场景 `{cls_name}` 失败（退出码 {proc.returncode}）")
        expected = media_dir / "videos" / scene_file.stem / q_folder / f"{cls_name}.mp4"
        if expected.exists():
            mp4_path = expected
        else:
            matches = list(media_dir.glob(f"videos/{scene_file.stem}/**/{cls_name}.mp4"))
            if not matches:
                raise FileNotFoundError(f"未找到渲染输出视频: {expected}")
            mp4_path = matches[0]

    # 校验输出视频真实帧数与时间轴精度
    with av.open(str(mp4_path)) as container:
        vstream = container.streams.video[0]
        actual_frames = int(vstream.frames)
        if actual_frames <= 0:
            actual_frames = sum(1 for _ in container.decode(video=0))

    part_data: Dict[str, Any] = {}
    if part_timeline.exists():
        part_data = json.loads(part_timeline.read_text(encoding="utf-8"))
        scene_entry = part_data.get("scenes", {}).get(cls_name)
        if scene_entry is not None:
            scene_entry["actual_frames"] = actual_frames
            scene_entry["fps"] = fps
            scene_entry["frame_accurate_duration"] = round(actual_frames / fps, 6)
            part_timeline.write_text(json.dumps(part_data, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "class_name": cls_name,
        "mp4_path": str(mp4_path),
        "actual_frames": actual_frames,
        "fps": fps,
        "part_timeline": str(part_timeline),
    }


def render_episode_scenes(
    *,
    project_root: Path,
    spec_path: Path,
    spec: Dict[str, Any],
    build_dir: Path,
    quality: str = "l",
    breath_scale: float = 1.0,
    encoder: str = "auto",
    workers: int = 1,
    fast_writer: bool = True,
    on_scene_done=None,
) -> Dict[str, Any]:
    """渲染 Spec 中的全部场景（支持多进程并行），安全合并 timeline.json 与 rendered_scenes.json。"""
    ffmpeg_exe = ensure_ffmpeg()
    resolved_enc = resolve_encoder(encoder, ffmpeg_exe, for_pyav=fast_writer)

    scene_file = project_root / spec["scene_file"]
    if not scene_file.exists():
        raise FileNotFoundError(f"找不到场景脚本: {scene_file}")

    media_dir = build_dir / "manim_media"
    frames_dir = build_dir / "frames"
    video_dir = build_dir / "video"
    frames_dir.mkdir(parents=True, exist_ok=True)
    video_dir.mkdir(parents=True, exist_ok=True)

    durations_path = build_dir / "audio" / "durations.json"
    timeline_path = frames_dir / "timeline.json"
    boards_dir = spec.get("boards_dir", "")

    scenes = spec.get("scenes", [])
    jobs: List[Dict[str, Any]] = []
    for sc in scenes:
        cls_name = sc["class_name"]
        jobs.append(
            {
                "project_root": str(project_root),
                "scene_file": str(scene_file),
                "class_name": cls_name,
                "media_dir": str(media_dir),
                "spec_path": str(spec_path.resolve()),
                "durations_path": str(durations_path.resolve()),
                "part_timeline": str((frames_dir / f".timeline_{cls_name}.json").resolve()),
                "quality": quality.lower(),
                "breath_scale": breath_scale,
                "encoder": resolved_enc,
                "fast_writer": fast_writer,
                "boards_dir": str(boards_dir),
            }
        )

    results_by_name: Dict[str, Dict[str, Any]] = {}
    effective_workers = max(1, min(int(workers), len(jobs)))

    if effective_workers == 1:
        for job in jobs:
            res = _render_single_scene_worker(job)
            results_by_name[res["class_name"]] = res
            if on_scene_done:
                on_scene_done(res)
    else:
        with ProcessPoolExecutor(max_workers=effective_workers) as pool:
            fut_map = {pool.submit(_render_single_scene_worker, job): job["class_name"] for job in jobs}
            for fut in as_completed(fut_map):
                res = fut.result()
                results_by_name[res["class_name"]] = res
                if on_scene_done:
                    on_scene_done(res)

    # 按 Spec 声明顺序汇总 rendered_scenes.json 与统一 timeline.json
    rendered_map: Dict[str, str] = {}
    merged_scenes: Dict[str, Any] = {}
    drift_warnings: List[str] = []

    for sc in scenes:
        cls_name = sc["class_name"]
        res = results_by_name[cls_name]
        rendered_map[cls_name] = res["mp4_path"]

        part_file = Path(res["part_timeline"])
        if part_file.exists():
            part_obj = json.loads(part_file.read_text(encoding="utf-8"))
            sc_entry = part_obj.get("scenes", {}).get(cls_name, {})
            if sc_entry:
                # 若实际帧数与时间轴时长有微小偏差，用实际帧时长兜底确保后续合成零漂移
                expected_dur = float(sc_entry.get("total_duration", 0.0))
                actual_dur = float(res["actual_frames"]) / float(res["fps"])
                if abs(actual_dur - expected_dur) > (2.5 / float(res["fps"])):
                    drift_warnings.append(
                        f"{cls_name}: 帧时长 {actual_dur:.3f}s 与记录时长 {expected_dur:.3f}s 存在偏差"
                    )
                sc_entry["total_duration"] = round(actual_dur, 4)
                merged_scenes[cls_name] = sc_entry
            part_file.unlink(missing_ok=True)

    timeline_obj = {
        "episode_id": spec.get("episode_id", "unknown"),
        "encoder": resolved_enc,
        "fast_writer": fast_writer,
        "scenes": merged_scenes,
    }
    timeline_path.write_text(json.dumps(timeline_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    (video_dir / "rendered_scenes.json").write_text(
        json.dumps(rendered_map, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    return {
        "encoder": resolved_enc,
        "workers": effective_workers,
        "rendered_scenes": rendered_map,
        "timeline_path": timeline_path,
        "drift_warnings": drift_warnings,
    }
