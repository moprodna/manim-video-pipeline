"""数学口语发音预处理 + Edge-TTS（带 Windows 离线降级）+ 双轨字幕与 B 站章节表生成。"""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Tuple

from pipeline.env_bootstrap import ensure_ffmpeg

# 默认数学符号 -> 中文自然口语读音映射表（解决原片“AI 读字母有气无力/读错”痛点）
DEFAULT_MATH_PRONUNCIATION: List[Tuple[str, str]] = [
    (r"2\s*\\?pi\s*i|2πi", "二倍派爱"),
    (r"\\pi|π", "派"),
    (r"f'\(([a-zA-Z])\)", r"f 一撇 \1"),
    (r"f\^\{\(n\)\}\(([a-zA-Z])\)", r"f 的 n 阶导在 \1 处的值"),
    (r"f\(([a-zA-Z])\)", r"f \1"),
    (r"F\(([a-zA-Z])\)", r"大 F \1"),
    (r"g\(([a-zA-Z])\)", r"g \1"),
    (r"c_\{-1\}|c_-1", "c 负一"),
    (r"z\^2", "z 平方"),
    (r"\bdz\b", "d z"),
    (r"\bdx\b", "d x"),
    (r"\bdy\b", "d y"),
    (r"∮|\\oint", "闭合路径积分"),
    (r"∫|\\int", "积分"),
    (r"≠|\\neq", "不等于"),
    (r"=", "等于"),
]


def preprocess_for_tts(text: str, custom_map: Dict[str, str] | None = None) -> str:
    """将面向视觉的显示讲稿转换为面向 TTS 朗读的自然口语稿。"""
    spoken = text.strip()
    if custom_map:
        for src, dst in custom_map.items():
            spoken = spoken.replace(src, dst)
    for pattern, repl in DEFAULT_MATH_PRONUNCIATION:
        spoken = re.sub(pattern, repl, spoken)
    # 移除纯视觉括号标记但保留括号内简短补充的平滑停顿
    spoken = re.sub(r"[（）()]", "，", spoken)
    spoken = re.sub(r"\s+", " ", spoken)
    return spoken.strip()


def probe_audio_duration(audio_path: Path, ffmpeg_exe: str) -> float:
    """通过 ffmpeg 解析音频精确时长（秒），不依赖额外 ffprobe。"""
    proc = subprocess.run(
        [ffmpeg_exe, "-i", str(audio_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not m:
        return 3.0
    h, mn, sec = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return round(h * 3600 + mn * 60 + sec, 3)


async def _synth_edge_tts(text: str, out_mp3: Path, voice: str, rate: str) -> None:
    import edge_tts  # type: ignore

    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicate.save(str(out_mp3))


def _synth_windows_sapi_fallback(text: str, out_mp3: Path, ffmpeg_exe: str, sapi_rate: int = 0) -> None:
    """离线兜底：使用 Windows 原生 System.Speech 合成 WAV 再转 MP3。"""
    tmp_wav = out_mp3.with_suffix(".wav")
    escaped = text.replace("'", "''")
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.Rate = {sapi_rate}; "
        f"$s.SetOutputToWaveFile('{str(tmp_wav)}'); "
        f"$s.Speak('{escaped}'); "
        "$s.Dispose();"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    subprocess.run(
        [ffmpeg_exe, "-y", "-i", str(tmp_wav), "-codec:a", "libmp3lame", "-qscale:a", "2", str(out_mp3)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if tmp_wav.exists():
        tmp_wav.unlink()


# 三档节奏预设：解决快节奏刷题党与慢节奏精学党的矛盾
PACING_PRESETS: Dict[str, Dict[str, Any]] = {
    "fast": {"edge_rate": "+8%", "sapi_rate": 2, "breath_scale": 0.45},
    "standard": {"edge_rate": "-5%", "sapi_rate": 0, "breath_scale": 1.0},
    "slow": {"edge_rate": "-15%", "sapi_rate": -2, "breath_scale": 1.65},
}


def generate_episode_tts(
    spec: Dict[str, Any],
    audio_dir: Path,
    force: bool = False,
    pacing: str = "standard",
) -> Dict[str, Any]:
    """为 Spec 中的所有 beat 生成语音并写出 durations.json。"""
    ffmpeg_exe = ensure_ffmpeg()
    audio_dir.mkdir(parents=True, exist_ok=True)

    preset = PACING_PRESETS.get(pacing, PACING_PRESETS["standard"])
    tts_cfg = spec.get("tts", {})
    voice = tts_cfg.get("voice", "zh-CN-YunxiNeural")
    rate = preset["edge_rate"] if pacing != "standard" else tts_cfg.get("rate", preset["edge_rate"])
    sapi_rate = int(preset["sapi_rate"])
    custom_map = tts_cfg.get("pronunciation_map", {})

    durations: Dict[str, float] = {}
    records: List[Dict[str, Any]] = []
    engine_used = "edge-tts"

    for scene in spec.get("scenes", []):
        for beat in scene.get("beats", []):
            beat_id = beat["id"]
            display_text = beat.get("speech", "").strip()
            spoken_text = beat.get("tts_override") or preprocess_for_tts(display_text, custom_map)
            out_mp3 = audio_dir / f"{beat_id}.mp3"

            if force or not out_mp3.exists():
                try:
                    asyncio.run(_synth_edge_tts(spoken_text, out_mp3, voice=voice, rate=rate))
                except Exception:
                    engine_used = "windows-sapi-fallback"
                    _synth_windows_sapi_fallback(spoken_text, out_mp3, ffmpeg_exe, sapi_rate=sapi_rate)

            dur = probe_audio_duration(out_mp3, ffmpeg_exe)
            durations[beat_id] = dur
            records.append(
                {
                    "beat_id": beat_id,
                    "scene": scene["class_name"],
                    "display_text": display_text,
                    "spoken_text": spoken_text,
                    "file": out_mp3.name,
                    "duration": dur,
                    "engine": engine_used,
                }
            )

    payload = {
        "episode_id": spec.get("episode_id", "unknown"),
        "pacing": pacing,
        "voice": voice,
        "rate": rate,
        "engine": engine_used,
        "beats": durations,
        "records": records,
    }
    (audio_dir / "durations.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return payload


def _fmt_srt_time(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    h, rem = divmod(ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, rem = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{rem:03d}"


def _fmt_ass_time(seconds: float) -> str:
    cs = int(round(max(0.0, seconds) * 100))
    h, rem = divmod(cs, 3600_00)
    m, rem = divmod(rem, 60_00)
    s, rem = divmod(rem, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{rem:02d}"


def _fmt_chapter_time(seconds: float) -> str:
    total = int(round(max(0.0, seconds)))
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


def _wrap_cn_subtitle(text: str, max_chars: int = 26) -> str:
    """将长句按自然标点切分为清爽的 1-2 行，便于阅读。"""
    clean = text.strip()
    if len(clean) <= max_chars:
        return clean
    parts = re.split(r"([，。；：、！？])", clean)
    lines: List[str] = []
    cur = ""
    for part in parts:
        if len(cur) + len(part) <= max_chars:
            cur += part
        else:
            if cur:
                lines.append(cur.strip())
            cur = part
    if cur:
        lines.append(cur.strip())
    return "\n".join(lines[:2])


def generate_subtitles_and_chapters(
    spec: Dict[str, Any],
    timeline: Dict[str, Any],
    out_dir: Path,
) -> Dict[str, Path]:
    """根据渲染后的真实全局时间轴，生成底部主字幕、顶部注释轨（SRT + 双轨 ASS）与 B 站章节表。"""
    out_dir.mkdir(parents=True, exist_ok=True)

    # 索引 beat 文本元数据
    beat_meta: Dict[str, Dict[str, Any]] = {}
    for sc in spec.get("scenes", []):
        for b in sc.get("beats", []):
            beat_meta[b["id"]] = b

    main_srt_lines: List[str] = []
    note_srt_lines: List[str] = []
    ass_events: List[str] = []
    chapters: List[str] = []

    offset = 0.0
    main_idx = 1
    note_idx = 1

    for sc in spec.get("scenes", []):
        sc_name = sc["class_name"]
        sc_data = timeline.get("scenes", {}).get(sc_name)
        if not sc_data:
            continue

        chapters.append(f"{_fmt_chapter_time(offset)} {sc.get('chapter_title', sc_name)}")

        for rec in sc_data.get("beats", []):
            bid = rec["beat_id"]
            meta = beat_meta.get(bid, {})
            g_start = offset + float(rec["start"])
            g_end = offset + float(rec["end"])
            speech_end = min(g_end, g_start + float(rec["audio_duration"]) + 0.25)

            display_text = meta.get("subtitle") or meta.get("speech", "")
            if display_text:
                wrapped = _wrap_cn_subtitle(display_text, max_chars=28)
                main_srt_lines.append(
                    f"{main_idx}\n{_fmt_srt_time(g_start)} --> {_fmt_srt_time(speech_end)}\n{wrapped}\n"
                )
                main_idx += 1
                ass_text = wrapped.replace("\n", r"\N")
                ass_events.append(
                    f"Dialogue: 0,{_fmt_ass_time(g_start)},{_fmt_ass_time(speech_end)},MainSub,,0,0,0,,{ass_text}"
                )

            top_note = meta.get("top_note", "").strip()
            if top_note:
                note_srt_lines.append(
                    f"{note_idx}\n{_fmt_srt_time(g_start)} --> {_fmt_srt_time(g_end)}\n{top_note}\n"
                )
                note_idx += 1
                ass_events.append(
                    f"Dialogue: 1,{_fmt_ass_time(g_start)},{_fmt_ass_time(g_end)},TopNote,,0,0,0,,注：{top_note}"
                )

        offset += float(sc_data.get("total_duration", 0.0))

    ass_header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 1
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: MainSub,Microsoft YaHei,54,&H00FFFFFF,&H0000FFFF,&H00101010,&H80000000,-1,0,0,0,100,100,1,0,1,3,1,2,60,60,44,1
Style: TopNote,Microsoft YaHei,36,&H00E8F4FF,&H0000FFFF,&H00000000,&HA014101C,0,0,0,0,100,100,1,0,3,10,0,8,80,80,26,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    main_srt_path = out_dir / "main.srt"
    note_srt_path = out_dir / "notes.srt"
    ass_path = out_dir / "combined.ass"
    chapters_path = out_dir / "chapters.txt"

    main_srt_path.write_text("\n".join(main_srt_lines), encoding="utf-8")
    note_srt_path.write_text("\n".join(note_srt_lines), encoding="utf-8")
    ass_path.write_text(ass_header + "\n".join(ass_events) + "\n", encoding="utf-8")
    chapters_path.write_text("\n".join(chapters) + "\n", encoding="utf-8")

    return {
        "main_srt": main_srt_path,
        "notes_srt": note_srt_path,
        "ass": ass_path,
        "chapters": chapters_path,
    }
