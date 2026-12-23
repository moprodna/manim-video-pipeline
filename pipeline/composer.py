"""FFmpeg 自动化合成器：零损拼母版 + 两遍响度标准化 + 内嵌章节元数据 + NVENC 硬编 + 精准双轨字幕。"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.writer import resolve_encoder
from pipeline.env_bootstrap import ensure_ffmpeg

# libass 按毫秒截断时间戳；抬升半毫秒采样再还原 PTS，避免字幕在整毫秒边界晚一帧
SUBTITLE_FILTER_TPL = "settb=1/1000000,setpts=PTS+500,ass={rel_ass},setpts=PTS-500"


def _run_ffmpeg(cmd: List[str], cwd: Path | None = None) -> str:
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
    return proc.stderr


def _measure_voice_mix(ffmpeg_exe: str, inputs: List[str], filters: str) -> str:
    """先测整集人声的综合响度和真峰值，再将测量值交给第二遍 loudnorm。"""
    target = "loudnorm=I=-14:TP=-1.8:LRA=11"
    report = _run_ffmpeg(
        [
            ffmpeg_exe,
            "-hide_banner",
            "-nostats",
            *inputs,
            "-filter_complex",
            f"{filters}{target}:print_format=json[aout]",
            "-map",
            "[aout]",
            "-f",
            "null",
            "-",
        ]
    )
    stats = json.loads(report[report.rindex("{") : report.rindex("}") + 1])
    if not math.isfinite(float(stats["input_i"])):
        return target
    return (
        f"{target}:measured_I={stats['input_i']}:measured_TP={stats['input_tp']}"
        f":measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}"
        f":offset={stats['target_offset']}"
    )


def concat_scene_videos(
    scene_videos: List[Path],
    out_video: Path,
    ffmpeg_exe: str,
    *,
    stream_copy: bool = True,
) -> Path:
    """将多个场景 MP4 拼接为无声整片；默认 -c copy 零损直拼，失败自动回退重编。"""
    out_video.parent.mkdir(parents=True, exist_ok=True)
    if len(scene_videos) == 1:
        shutil.copy2(scene_videos[0], out_video)
        return out_video

    list_file = out_video.parent / "concat_list.txt"
    lines = [f"file '{p.resolve().as_posix()}'" for p in scene_videos]
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if stream_copy:
        try:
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
                    "copy",
                    "-an",
                    str(out_video),
                ]
            )
            return out_video
        except RuntimeError:
            pass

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
    """按 timeline.json 毫秒级精确对齐干声，默认执行轻压缩 + 两遍 -14 LUFS 标准化，并可选混入 BGM。"""
    out_audio.parent.mkdir(parents=True, exist_ok=True)

    inputs: List[str] = []
    filter_parts: List[str] = []
    mix_labels: List[str] = []

    offset = 0.0
    total_duration = 0.0
    input_idx = 0
    tts = spec.get("tts", {})
    trim_silence = bool(tts.get("trim_trailing_silence", True))
    two_pass = bool(tts.get("two_pass_loudness", True))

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
            trim = f"atrim=duration={rec['audio_duration']}," if trim_silence else ""
            filter_parts.append(f"[{input_idx}:a]{trim}adelay={delay_ms}|{delay_ms},apad=pad_dur=0.2[{lbl}]")
            mix_labels.append(f"[{lbl}]")
            input_idx += 1

        offset += float(sc_data.get("total_duration", 0.0))
        total_duration = offset

    if input_idx == 0:
        _run_ffmpeg(
            [
                ffmpeg_exe,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=48000:cl=stereo",
                "-t",
                f"{max(1.0, total_duration):.3f}",
                "-c:a",
                "aac",
                str(out_audio),
            ]
        )
        return out_audio

    inputs.extend(["-f", "lavfi", "-t", f"{max(1.0, total_duration):.3f}", "-i", "anullsrc=r=48000:cl=stereo"])
    silence_lbl = f"[{input_idx}:a]"
    next_idx = input_idx + 1
    all_mix = "".join(mix_labels) + silence_lbl
    mix = f"{all_mix}amix=inputs={input_idx + 1}:duration=longest:dropout_transition=0:normalize=0,"

    if two_pass:
        mix += "aformat=channel_layouts=stereo,acompressor=threshold=0.10:ratio=2:attack=1:release=100,"
        loudness = _measure_voice_mix(ffmpeg_exe, inputs, ";".join([*filter_parts, mix]))
        loudness += ",aresample=48000"
    else:
        loudness = "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000"

    # 可选极低音量 BGM 混音（默认不开启，维持无 BGM 高密度学习体验）
    bgm_cfg = spec.get("bgm") or {}
    bgm_path_raw = bgm_cfg.get("path")
    if bgm_path_raw and Path(bgm_path_raw).exists():
        bgm_vol_db = float(bgm_cfg.get("volume_db", -24.0))
        fade_out_start = max(0.0, total_duration - 2.0)
        inputs.extend(["-stream_loop", "-1", "-i", str(Path(bgm_path_raw))])
        filter_parts.append(f"{mix}{loudness}[voice]")
        filter_parts.append(
            f"[{next_idx}:a]atrim=0:{total_duration:.3f},volume={bgm_vol_db}dB,"
            f"afade=t=in:st=0:d=1.2,afade=t=out:st={fade_out_start:.3f}:d=2.0,aresample=48000[bgm]"
        )
        filter_parts.append("[voice][bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]")
    else:
        filter_parts.append(f"{mix}{loudness}[aout]")

    part_audio = out_audio.with_suffix(".part.m4a")
    _run_ffmpeg(
        [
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
            str(part_audio),
        ]
    )
    part_audio.replace(out_audio)
    return out_audio


def compose_final_video(
    spec: Dict[str, Any],
    timeline: Dict[str, Any],
    scene_videos: List[Path],
    audio_dir: Path,
    ass_path: Path,
    build_root: Path,
    burn_subtitles: bool = True,
    *,
    encoder: str = "auto",
    ffmeta_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """产出两份带内嵌章节与 +faststart 的成品：纯净母版 `master_clean.mp4` 与双轨硬字幕版 `final.mp4`。"""
    ffmpeg_exe = ensure_ffmpeg()
    resolved_enc = resolve_encoder(encoder, ffmpeg_exe, for_pyav=False)
    video_dir = build_root / "video"
    video_dir.mkdir(parents=True, exist_ok=True)

    silent_concat = concat_scene_videos(scene_videos, video_dir / "silent_concat.mp4", ffmpeg_exe, stream_copy=True)
    synced_audio = build_synced_audio_track(spec, timeline, audio_dir, video_dir / "synced_voice.m4a", ffmpeg_exe)

    has_meta = ffmeta_path is not None and ffmeta_path.exists()
    master_clean = video_dir / "master_clean.mp4"
    master_part = video_dir / "master_clean.part.mp4"
    mux_cmd = [
        ffmpeg_exe,
        "-y",
        "-i",
        str(silent_concat),
        "-i",
        str(synced_audio),
    ]
    if has_meta:
        mux_cmd.extend(["-f", "ffmetadata", "-i", str(ffmeta_path)])
    mux_cmd.extend(["-map", "0:v:0", "-map", "1:a:0"])
    if has_meta:
        mux_cmd.extend(["-map_metadata", "2", "-map_chapters", "2"])
    mux_cmd.extend(["-c:v", "copy", "-c:a", "copy", "-shortest", "-movflags", "+faststart", str(master_part)])
    _run_ffmpeg(mux_cmd)
    master_part.replace(master_clean)

    final_mp4 = video_dir / "final.mp4"
    if burn_subtitles and ass_path.exists():
        rel_ass = ass_path.resolve().relative_to(build_root.resolve()).as_posix()
        rel_in = master_clean.resolve().relative_to(build_root.resolve()).as_posix()
        rel_part = (video_dir / "final.part.mp4").resolve().relative_to(build_root.resolve()).as_posix()

        vcodec_args = (
            ["-c:v", "h264_nvenc", "-preset", "p3", "-rc", "constqp", "-qp", "16"]
            if resolved_enc == "nvenc"
            else ["-c:v", "libx264", "-crf", "17", "-preset", "veryfast"]
        )
        burn_cmd = [
            ffmpeg_exe,
            "-y",
            "-i",
            rel_in,
            "-vf",
            SUBTITLE_FILTER_TPL.format(rel_ass=rel_ass),
            *vcodec_args,
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "copy",
            "-map_metadata",
            "0",
            "-map_chapters",
            "0",
            "-movflags",
            "+faststart",
            rel_part,
        ]
        _run_ffmpeg(burn_cmd, cwd=build_root)
        (video_dir / "final.part.mp4").replace(final_mp4)
    else:
        shutil.copy2(master_clean, final_mp4)

    return {
        "master_clean": master_clean,
        "final": final_mp4,
        "audio": synced_audio,
        "encoder": resolved_enc,
    }
