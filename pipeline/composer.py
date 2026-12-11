"""FFmpeg 自动化合成器：多场景无缝拼接 + 帧级音频对轨 + -14 LUFS 响度标准化 + 双轨硬字幕烧录。"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Dict, List

from pipeline.env_bootstrap import ensure_ffmpeg


def _run_ffmpeg(cmd: List[str], cwd: Path | None = None) -> None:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg 执行失败:\nCMD: {' '.join(cmd)}\nSTDERR:\n{proc.stderr[-1500:]}")


def concat_scene_videos(scene_videos: List[Path], out_video: Path, ffmpeg_exe: str) -> Path:
    """将多个场景 MP4 拼接为无声整片。"""
    out_video.parent.mkdir(parents=True, exist_ok=True)
    if len(scene_videos) == 1:
        import shutil

        shutil.copy2(scene_videos[0], out_video)
        return out_video

    list_file = out_video.parent / "concat_list.txt"
    lines = [f"file '{p.resolve().as_posix()}'" for p in scene_videos]
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 统一重编码为一致帧率与像素格式，避免 concat copy 时时间戳跳变
    _run_ffmpeg(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "18",
            "-preset",
            "fast",
            "-an",
            str(out_video),
        ]
    )
    return out_video


def build_synced_audio_track(
    spec: Dict[str, Any],
    timeline: Dict[str, Any],
    audio_dir: Path,
    out_audio: Path,
    ffmpeg_exe: str,
) -> Path:
    """按 timeline.json 中每个 beat 的精确全局起始时刻（毫秒级 adelay）合成完整干声并做 -14 LUFS 标准化。"""
    out_audio.parent.mkdir(parents=True, exist_ok=True)

    inputs: List[str] = []
    filter_parts: List[str] = []
    mix_labels: List[str] = []

    offset = 0.0
    total_duration = 0.0
    input_idx = 0

    for sc in spec.get("scenes", []):
        sc_name = sc["class_name"]
        sc_data = timeline.get("scenes", {}).get(sc_name)
        if not sc_data:
            continue
        for rec in sc_data.get("beats", []):
            bid = rec["beat_id"]
            mp3_path = audio_dir / f"{bid}.mp3"
            if not mp3_path.exists():
                continue
            delay_ms = max(0, int(round((offset + float(rec["start"])) * 1000)))
            inputs.extend(["-i", str(mp3_path)])
            lbl = f"a{input_idx}"
            filter_parts.append(f"[{input_idx}:a]adelay={delay_ms}|{delay_ms},apad=pad_dur=0.2[{lbl}]")
            mix_labels.append(f"[{lbl}]")
            input_idx += 1

        offset += float(sc_data.get("total_duration", 0.0))
        total_duration = offset

    if input_idx == 0:
        # 兜底生成静音音轨
        _run_ffmpeg(
            [
                ffmpeg_exe,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=stereo",
                "-t",
                f"{max(1.0, total_duration):.3f}",
                "-c:a",
                "aac",
                str(out_audio),
            ]
        )
        return out_audio

    # 添加一条与视频总长对齐的静音基底，确保音轨尾部不被提前截断
    inputs.extend(["-f", "lavfi", "-t", f"{max(1.0, total_duration):.3f}", "-i", "anullsrc=r=44100:cl=stereo"])
    silence_lbl = f"[{input_idx}:a]"
    all_mix = "".join(mix_labels) + silence_lbl
    # amix 后做 B 站人声标准 -14 LUFS 响度归一化（无 BGM 场景确保清晰饱满不爆音）
    filter_parts.append(
        f"{all_mix}amix=inputs={input_idx + 1}:duration=longest:dropout_transition=0:normalize=0,"
        f"loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
    )

    cmd = [
        ffmpeg_exe,
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "[aout]",
        "-t",
        f"{max(1.0, total_duration):.3f}",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        str(out_audio),
    ]
    _run_ffmpeg(cmd)
    return out_audio


def compose_final_video(
    spec: Dict[str, Any],
    timeline: Dict[str, Any],
    scene_videos: List[Path],
    audio_dir: Path,
    ass_path: Path,
    build_root: Path,
    burn_subtitles: bool = True,
) -> Dict[str, Path]:
    """产出两份成品：无字幕纯净母版 `master_clean.mp4` 与双轨硬字幕发布版 `final.mp4`。"""
    ffmpeg_exe = ensure_ffmpeg()
    video_dir = build_root / "video"
    video_dir.mkdir(parents=True, exist_ok=True)

    silent_concat = concat_scene_videos(scene_videos, video_dir / "silent_concat.mp4", ffmpeg_exe)
    synced_audio = build_synced_audio_track(spec, timeline, audio_dir, video_dir / "synced_voice.m4a", ffmpeg_exe)

    master_clean = video_dir / "master_clean.mp4"
    _run_ffmpeg(
        [
            ffmpeg_exe,
            "-y",
            "-i",
            str(silent_concat),
            "-i",
            str(synced_audio),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "copy",
            "-shortest",
            str(master_clean),
        ]
    )

    final_mp4 = video_dir / "final.mp4"
    if burn_subtitles and ass_path.exists():
        # 使用相对路径规避 Windows FFmpeg subtitles/ass filter 盘符冒号转义坑
        rel_ass = ass_path.resolve().relative_to(build_root.resolve()).as_posix()
        rel_in = master_clean.resolve().relative_to(build_root.resolve()).as_posix()
        rel_out = final_mp4.resolve().relative_to(build_root.resolve()).as_posix()
        _run_ffmpeg(
            [
                ffmpeg_exe,
                "-y",
                "-i",
                rel_in,
                "-vf",
                f"ass={rel_ass}",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-crf",
                "18",
                "-preset",
                "fast",
                "-c:a",
                "copy",
                rel_out,
            ],
            cwd=build_root,
        )
    else:
        import shutil

        shutil.copy2(master_clean, final_mp4)

    return {
        "master_clean": master_clean,
        "final": final_mp4,
        "audio": synced_audio,
    }
