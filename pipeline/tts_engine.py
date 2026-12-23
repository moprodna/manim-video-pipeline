"""数学口语预处理 + 并发哈希缓存 TTS（多后端/词级时间戳/防静默降级）+ 双轨字幕与章节元数据。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import unicodedata
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from pipeline.env_bootstrap import ensure_ffmpeg

# 默认数学符号 -> 中文自然口语读音映射表（融合复变函数、高数与运筹学实战积累）
DEFAULT_MATH_PRONUNCIATION: List[Tuple[str, str]] = [
    (r"2\s*\\?pi\s*i|2πi", "二派艾"),
    (r"\\pi|π", "派"),
    (r"f'\(([a-zA-Z])\)", r"f 一撇 \1"),
    (r"f\^\{\(n\)\}\(([a-zA-Z])\)", r"f 的 n 阶导在 \1 处的值"),
    (r"f\(([a-zA-Z])\)", r"f \1"),
    (r"F\(([a-zA-Z])\)", r"大 F \1"),
    (r"g\(([a-zA-Z])\)", r"g \1"),
    (r"c_\{-1\}|c_-1|c₋₁", "c 负一"),
    (r"z\^2|z²", "z 平方"),
    (r"z\^3|z³", "z 的三次方"),
    (r"ζ", "泽塔"),
    (r"θ", "西塔"),
    (r"ε", "艾普西隆"),
    (r"δ", "德尔塔"),
    (r"γ", "伽马"),
    (r"\bdz\b", "d z"),
    (r"\bdx\b", "d x"),
    (r"\bdy\b", "d y"),
    (r"∮|\\oint", "闭合路径积分"),
    (r"∫|\\int", "积分"),
    (r"≠|\\neq", "不等于"),
    (r"≤|\\le", "小于等于"),
    (r"≥|\\ge", "大于等于"),
    (r"=", "等于"),
]

FALLBACK_ENGINE = "windows-sapi-fallback"

_SUBSCRIPT_DIGITS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "零一二三四五六七八九")

# 三档节奏预设：解决快节奏刷题党与慢节奏精学党的矛盾
PACING_PRESETS: Dict[str, Dict[str, Any]] = {
    "fast": {"edge_rate": "+8%", "sapi_rate": 2, "breath_scale": 0.45},
    "standard": {"edge_rate": "-5%", "sapi_rate": 0, "breath_scale": 1.0},
    "slow": {"edge_rate": "-15%", "sapi_rate": -2, "breath_scale": 1.65},
}


def preprocess_for_tts(text: str, custom_map: Dict[str, str] | None = None) -> str:
    """将面向视觉的显示讲稿转换为面向 TTS 朗读的自然口语稿。"""
    spoken = text.strip()
    if custom_map:
        for src, dst in custom_map.items():
            spoken = spoken.replace(src, dst)
    for pattern, repl in DEFAULT_MATH_PRONUNCIATION:
        spoken = re.sub(pattern, repl, spoken)
    spoken = spoken.translate(_SUBSCRIPT_DIGITS)
    spoken = re.sub(r"[（）()]", "，", spoken)
    spoken = re.sub(r"\s+", " ", spoken)
    return spoken.strip()


def probe_audio_duration(audio_path: Path, ffmpeg_exe: str, *, trim_trailing_silence: bool = True) -> float:
    """读取时间轴所需的音频时长，默认扣除配音末尾的长静音并留 180ms 气口。"""
    command = [ffmpeg_exe, "-i", str(audio_path)]
    if trim_trailing_silence:
        command.extend(["-nostats", "-af", "silencedetect=noise=-58dB:duration=0.32", "-f", "null", "-"])
    proc = subprocess.run(
        command,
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
    duration = h * 3600 + mn * 60 + sec
    if trim_trailing_silence and proc.returncode == 0:
        intervals = re.findall(r"silence_end:\s*([\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)", proc.stderr)
        if intervals:
            end, length = map(float, intervals[-1])
            if abs(end - duration) <= 0.03 and end > length:
                duration = min(duration, end - length + 0.18)
    return round(max(0.2, duration), 3)


async def _synth_edge_tts(
    text: str,
    out_mp3: Path,
    voice: str,
    rate: str,
    *,
    collect_words: bool = True,
) -> List[Dict[str, Any]]:
    """通过 Edge-TTS 原子写入音频，并同步捕获精确的 WordBoundary 词级时间戳。"""
    import edge_tts  # type: ignore

    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    part_path = out_mp3.with_suffix(".part")
    boundary = "WordBoundary" if collect_words else "SentenceBoundary"
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate, boundary=boundary)

    words: List[Dict[str, Any]] = []
    audio_bytes = bytearray()
    async for chunk in communicate.stream():
        ctype = chunk.get("type")
        if ctype == "audio":
            audio_bytes.extend(chunk["data"])
        elif ctype in ("WordBoundary", "SentenceBoundary"):
            words.append(
                {
                    "text": str(chunk.get("text", "")),
                    "start": round(float(chunk.get("offset", 0)) / 10_000_000.0, 4),
                    "duration": round(float(chunk.get("duration", 0)) / 10_000_000.0, 4),
                }
            )

    if len(audio_bytes) < 512:
        raise RuntimeError(f"Edge-TTS 返回音频过短（{len(audio_bytes)} 字节）")
    part_path.write_bytes(audio_bytes)
    os.replace(part_path, out_mp3)
    return words


def _synth_windows_sapi_fallback(text: str, out_mp3: Path, ffmpeg_exe: str, sapi_rate: int = 0) -> None:
    """离线兜底：使用 Windows 原生 System.Speech 合成 WAV 再转 MP3。"""
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    tmp_wav = out_mp3.with_suffix(".wav")
    part_mp3 = out_mp3.with_suffix(".part.mp3")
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
        [ffmpeg_exe, "-y", "-i", str(tmp_wav), "-codec:a", "libmp3lame", "-qscale:a", "2", str(part_mp3)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    os.replace(part_mp3, out_mp3)
    if tmp_wav.exists():
        tmp_wav.unlink()


def _synth_http_api(text: str, out_mp3: Path, tts_cfg: Dict[str, Any], ffmpeg_exe: str) -> None:
    """可插拔 HTTP TTS 后端：支持对接本地 Fish Speech / CosyVoice / GPT-SoVITS / OpenAI 兼容接口。"""
    api_cfg = tts_cfg.get("http_api") or {}
    url = api_cfg.get("url")
    if not url:
        raise ValueError("tts.backend=http_api 时必须在 Spec 中配置 tts.http_api.url")

    headers = {"Content-Type": "application/json", **(api_cfg.get("headers") or {})}
    template = dict(api_cfg.get("payload") or {})
    text_field = api_cfg.get("text_field", "input")
    template[text_field] = text
    if "voice" in tts_cfg and "voice" not in template and api_cfg.get("send_voice", True):
        template["voice"] = tts_cfg["voice"]

    body = json.dumps(template, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    timeout = float(api_cfg.get("timeout", 60))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        content_type = resp.headers.get("Content-Type", "")

    if len(raw) < 512:
        raise RuntimeError(f"HTTP TTS 返回内容异常（{len(raw)} 字节）")

    raw_ext = ".wav" if "wav" in content_type.lower() or api_cfg.get("format") == "wav" else ".mp3"
    tmp_raw = out_mp3.with_suffix(f".api{raw_ext}")
    tmp_raw.write_bytes(raw)
    if raw_ext == ".mp3":
        os.replace(tmp_raw, out_mp3)
    else:
        part_mp3 = out_mp3.with_suffix(".part.mp3")
        subprocess.run(
            [ffmpeg_exe, "-y", "-i", str(tmp_raw), "-codec:a", "libmp3lame", "-qscale:a", "2", str(part_mp3)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        os.replace(part_mp3, out_mp3)
        tmp_raw.unlink(missing_ok=True)


def _find_local_audio(beat_id: str, tts_cfg: Dict[str, Any]) -> Optional[Path]:
    src_dir = Path(tts_cfg.get("local_dir", ""))
    for ext in (".mp3", ".wav", ".m4a", ".flac"):
        cand = src_dir / f"{beat_id}{ext}"
        if cand.exists():
            return cand
    return None


def _import_local_audio(beat_id: str, out_mp3: Path, tts_cfg: Dict[str, Any], ffmpeg_exe: str) -> None:
    """从本地真人录音目录按 beat_id 导入音频（支持 .mp3/.wav/.m4a/.flac）。"""
    src_dir = Path(tts_cfg.get("local_dir", ""))
    if not src_dir.exists():
        raise FileNotFoundError(f"找不到本地录音目录: {src_dir}")
    found = _find_local_audio(beat_id, tts_cfg)
    if not found:
        raise FileNotFoundError(f"本地录音目录 `{src_dir}` 缺少 `{beat_id}.(mp3|wav|m4a|flac)`")
    if found.suffix.lower() == ".mp3":
        shutil.copy2(found, out_mp3)
    else:
        part_mp3 = out_mp3.with_suffix(".part.mp3")
        subprocess.run(
            [ffmpeg_exe, "-y", "-i", str(found), "-codec:a", "libmp3lame", "-qscale:a", "2", str(part_mp3)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        os.replace(part_mp3, out_mp3)


def _beat_fingerprint(
    backend: str,
    spoken_text: str,
    voice: str,
    rate: str,
    trim_silence: bool,
    extra: Any = None,
) -> str:
    payload = json.dumps(
        {
            "backend": backend,
            "text": spoken_text,
            "voice": voice,
            "rate": rate,
            "trim": trim_silence,
            "extra": extra,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


def generate_episode_tts(
    spec: Dict[str, Any],
    audio_dir: Path,
    force: bool = False,
    pacing: str = "standard",
    *,
    strict: bool = False,
    concurrency: int = 4,
    max_retries: int = 4,
    trust_existing: bool = False,
) -> Dict[str, Any]:
    """为 Spec 中的所有 beat 并发合成/缓存语音，写出 durations.json（含 word_timings）与 manifest.json。

    `trust_existing=True` 会直接采用 manifest 未记录的同名 mp3，仅适用于 beat_id 已含文本哈希的调用方。
    """
    ffmpeg_exe = ensure_ffmpeg()
    audio_dir.mkdir(parents=True, exist_ok=True)

    preset = PACING_PRESETS.get(pacing, PACING_PRESETS["standard"])
    tts_cfg = spec.get("tts", {})
    backend = str(tts_cfg.get("backend", "edge")).lower()
    voice = str(tts_cfg.get("voice", "zh-CN-YunxiNeural"))
    rate = str(preset["edge_rate"] if pacing != "standard" else tts_cfg.get("rate", preset["edge_rate"]))
    sapi_rate = int(preset["sapi_rate"])
    custom_map = tts_cfg.get("pronunciation_map", {})
    trim_silence = bool(tts_cfg.get("trim_trailing_silence", True))

    manifest_path = audio_dir / "manifest.json"
    old_manifest: Dict[str, Any] = {}
    if manifest_path.exists():
        try:
            old_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            old_manifest = {}

    tasks_meta: List[Dict[str, Any]] = []
    for scene in spec.get("scenes", []):
        for beat in scene.get("beats", []):
            beat_id = beat["id"]
            display_text = beat.get("speech", "").strip()
            spoken_text = beat.get("tts_override") or preprocess_for_tts(display_text, custom_map)
            extra: Any = tts_cfg.get("http_api") or tts_cfg.get("local_dir")
            if backend == "local_dir":
                # 指纹包含录音内容，重录同名文件后缓存自动失效
                source = _find_local_audio(beat_id, tts_cfg)
                digest = hashlib.sha1(source.read_bytes()).hexdigest() if source else None
                extra = {"dir": tts_cfg.get("local_dir"), "sha1": digest}
            fp = _beat_fingerprint(
                backend=backend,
                spoken_text=spoken_text,
                voice=voice,
                rate=rate,
                trim_silence=trim_silence,
                extra=extra,
            )
            tasks_meta.append(
                {
                    "beat_id": beat_id,
                    "scene": scene["class_name"],
                    "display_text": display_text,
                    "spoken_text": spoken_text,
                    "fingerprint": fp,
                    "out_mp3": audio_dir / f"{beat_id}.mp3",
                }
            )

    new_manifest: Dict[str, Any] = {}
    fallback_beats: List[str] = []
    results: Dict[str, Tuple[str, List[Dict[str, Any]], bool]] = {}

    for item in tasks_meta:
        bid = item["beat_id"]
        out_mp3 = item["out_mp3"]
        if force or not out_mp3.exists() or out_mp3.stat().st_size <= 512:
            continue
        cached = old_manifest.get(bid)
        if cached and cached.get("fingerprint") == item["fingerprint"]:
            engine = cached.get("engine", backend)
            if engine == FALLBACK_ENGINE:
                if strict:
                    continue  # 严格模式不接受此前降级生成的离线语音
                fallback_beats.append(bid)
            results[bid] = (engine, cached.get("word_timings", []), True)
            new_manifest[bid] = cached
        elif trust_existing and not cached:
            results[bid] = ("cached-existing", [], True)
    cache_hits = len(results)

    def _save_manifest() -> None:
        manifest_path.write_text(json.dumps(new_manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # 先作废即将重合成的旧条目：即使中途失败，磁盘上的 mp3 也不会与过期指纹对上
    _save_manifest()

    async def _run_all() -> None:
        sem = asyncio.Semaphore(max(1, concurrency))

        async def _worker(item: Dict[str, Any]) -> None:
            bid = item["beat_id"]
            out_mp3: Path = item["out_mp3"]
            if bid in results:
                return

            if backend == "local_dir":
                await asyncio.to_thread(_import_local_audio, bid, out_mp3, tts_cfg, ffmpeg_exe)
                results[bid] = ("local_dir", [], False)
                return

            if backend == "http_api":
                await asyncio.to_thread(_synth_http_api, item["spoken_text"], out_mp3, tts_cfg, ffmpeg_exe)
                results[bid] = ("http_api", [], False)
                return

            if backend == "sapi":
                await asyncio.to_thread(_synth_windows_sapi_fallback, item["spoken_text"], out_mp3, ffmpeg_exe, sapi_rate)
                results[bid] = ("windows-sapi", [], False)
                return

            # 默认 backend == "edge"：异步并发 + 指数退避重试 + WordBoundary
            async with sem:
                last_err: Optional[Exception] = None
                for attempt in range(max_retries):
                    try:
                        words = await _synth_edge_tts(item["spoken_text"], out_mp3, voice=voice, rate=rate)
                        results[bid] = ("edge-tts", words, False)
                        return
                    except Exception as exc:
                        last_err = exc
                        if attempt + 1 < max_retries:
                            await asyncio.sleep(min(8.0, 1.0 * (2**attempt)))

                if strict:
                    raise RuntimeError(
                        f"Edge-TTS 合成 `{bid}` 连续重试 {max_retries} 次仍失败（已启用 --strict-tts 禁止静默降级）：{last_err}"
                    )
                await asyncio.to_thread(_synth_windows_sapi_fallback, item["spoken_text"], out_mp3, ffmpeg_exe, sapi_rate)
                fallback_beats.append(bid)
                results[bid] = (FALLBACK_ENGINE, [], False)

        await asyncio.gather(*(_worker(item) for item in tasks_meta))

    try:
        asyncio.run(_run_all())
    finally:
        # 部分节拍失败时也登记已完成的，重跑只补缺口
        for item in tasks_meta:
            bid = item["beat_id"]
            if bid in results and bid not in new_manifest:
                engine, words, _ = results[bid]
                new_manifest[bid] = {"fingerprint": item["fingerprint"], "engine": engine, "word_timings": words}
        _save_manifest()

    durations: Dict[str, float] = {}
    word_timings: Dict[str, List[Dict[str, Any]]] = {}
    records: List[Dict[str, Any]] = []
    engines_seen: List[str] = []

    for item in tasks_meta:
        bid = item["beat_id"]
        out_mp3: Path = item["out_mp3"]
        engine, words, from_cache = results[bid]
        engines_seen.append(engine)

        entry = new_manifest[bid]
        if from_cache and "duration" in entry:
            dur = float(entry["duration"])
        else:
            dur = probe_audio_duration(out_mp3, ffmpeg_exe, trim_trailing_silence=trim_silence)

        durations[bid] = dur
        word_timings[bid] = words
        new_manifest[bid] = {
            "fingerprint": item["fingerprint"],
            "engine": engine,
            "duration": dur,
            "word_timings": words,
        }
        records.append(
            {
                "beat_id": bid,
                "scene": item["scene"],
                "display_text": item["display_text"],
                "spoken_text": item["spoken_text"],
                "file": out_mp3.name,
                "duration": dur,
                "engine": engine,
                "cached": from_cache,
                "word_count": len(words),
            }
        )

    _save_manifest()

    primary_engine = engines_seen[0] if engines_seen else backend
    if fallback_beats:
        primary_engine = f"{primary_engine} (fallback:{len(fallback_beats)})"

    payload = {
        "episode_id": spec.get("episode_id", "unknown"),
        "pacing": pacing,
        "backend": backend,
        "voice": voice,
        "rate": rate,
        "engine": primary_engine,
        "cache_hits": cache_hits,
        "fallback_beats": fallback_beats,
        "beats": durations,
        "word_timings": word_timings,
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


def _visual_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in ("F", "W") else 1 for c in text)


def _wrap_cn_subtitle(text: str, max_chars: int = 26) -> str:
    """按全角字宽估算行长，长句在接近中点的标点之后换行。"""
    clean = text.strip()
    punctuation = "，。；：、！？"
    width = 0
    breaks: Dict[int, int] = {}
    for index, char in enumerate(clean):
        if index and clean[index - 1] in punctuation and char not in punctuation:
            breaks[index] = width
        width += 2 if unicodedata.east_asian_width(char) in ("F", "W") else 1

    if width <= max_chars * 2 or not breaks:
        return clean
    split_at = min(breaks, key=lambda pos: abs(2 * breaks[pos] - width))
    return clean[:split_at].rstrip() + "\n" + clean[split_at:].lstrip()


def auto_split_captions(
    display_text: str,
    g_start: float,
    speech_end: float,
    audio_duration: float,
    word_timings: Optional[List[Dict[str, Any]]] = None,
    max_single_width: int = 58,
) -> List[Tuple[str, float, float]]:
    """当单句字幕过长且包含子句标点时，优先借助词级时间戳自动分条切分字幕。"""
    clean = display_text.strip()
    if not clean:
        return []
    if _visual_width(clean) <= max_single_width:
        return [(clean, g_start, speech_end)]

    raw_parts = [p.strip() for p in re.split(r"(?<=[。！？；])", clean) if p.strip()]
    if len(raw_parts) <= 1:
        # 退一步按逗号在中段拆成 2 条
        comma_parts = [p.strip() for p in re.split(r"(?<=[，])", clean) if p.strip()]
        if len(comma_parts) >= 2:
            mid = len(comma_parts) // 2
            raw_parts = ["".join(comma_parts[:mid]), "".join(comma_parts[mid:])]
        else:
            return [(clean, g_start, speech_end)]

    # 合并过短碎片（少于 6 个全角字宽）
    segments: List[str] = []
    for part in raw_parts:
        if segments and _visual_width(part) < 12:
            segments[-1] += part
        else:
            segments.append(part)
    if len(segments) <= 1:
        return [(clean, g_start, speech_end)]

    # 尝试使用词级时间戳确定每段真实起点；缺失时按字符权重平滑分配
    starts: List[float] = [g_start]
    total_chars = max(1, sum(len(s) for s in segments))
    acc_chars = len(segments[0])

    joined_words = ""
    word_spans: List[Tuple[int, int, float]] = []
    if word_timings:
        for w in word_timings:
            t = str(w.get("text", ""))
            s0 = len(joined_words)
            joined_words += t
            word_spans.append((s0, len(joined_words), float(w.get("start", 0.0))))

    for seg in segments[1:]:
        hit: Optional[float] = None
        probe = re.sub(r"[，。；：、！？\s]", "", seg)[:4]
        if probe and joined_words:
            pos = joined_words.find(probe)
            if pos >= 0:
                for s0, e0, sec in word_spans:
                    if s0 <= pos < e0:
                        hit = g_start + sec
                        break
        if hit is None:
            hit = g_start + (acc_chars / total_chars) * audio_duration
        starts.append(max(starts[-1] + 0.25, min(speech_end - 0.25, hit)))
        acc_chars += len(seg)

    ends = starts[1:] + [speech_end]
    return [(seg, st, ed) for seg, st, ed in zip(segments, starts, ends)]


def generate_subtitles_and_chapters(
    spec: Dict[str, Any],
    timeline: Dict[str, Any],
    out_dir: Path,
    word_timings: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> Dict[str, Path]:
    """根据全局时间轴生成底部主字幕、顶部注释轨（SRT + ASS）、B 站章节表及 FFmpeg 内嵌章节元数据。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    word_timings = word_timings or {}

    beat_meta: Dict[str, Dict[str, Any]] = {}
    for sc in spec.get("scenes", []):
        for b in sc.get("beats", []):
            beat_meta[b["id"]] = b

    main_srt_lines: List[str] = []
    note_srt_lines: List[str] = []
    ass_events: List[str] = []
    chapters: List[str] = []
    ffmeta_lines: List[str] = [";FFMETADATA1", f"title={spec.get('title', spec.get('episode_id', ''))}"]

    offset = 0.0
    main_idx = 1
    note_idx = 1

    for sc in spec.get("scenes", []):
        sc_name = sc["class_name"]
        sc_data = timeline.get("scenes", {}).get(sc_name)
        if not sc_data:
            continue

        sc_dur = float(sc_data.get("total_duration", 0.0))
        ch_title = str(sc.get("chapter_title", sc_name))
        chapters.append(f"{_fmt_chapter_time(offset)} {ch_title}")
        ffmeta_lines.extend(
            [
                "[CHAPTER]",
                "TIMEBASE=1/1000",
                f"START={int(round(offset * 1000))}",
                f"END={int(round((offset + sc_dur) * 1000))}",
                f"title={ch_title}",
            ]
        )

        for rec in sc_data.get("beats", []):
            bid = rec["beat_id"]
            meta = beat_meta.get(bid, {})
            g_start = offset + float(rec["start"])
            g_end = offset + float(rec["end"])
            audio_duration = float(rec["audio_duration"])
            speech_end = min(g_end, g_start + audio_duration + 0.25)

            cues = meta.get("subtitle_cues")
            if cues:
                starts = [g_start + float(cue["start"]) * audio_duration for cue in cues]
                captions = [(cue["text"], st, ed) for cue, st, ed in zip(cues, starts, starts[1:] + [speech_end])]
            else:
                display_text = meta.get("subtitle") or meta.get("speech", "")
                captions = auto_split_captions(
                    display_text,
                    g_start=g_start,
                    speech_end=speech_end,
                    audio_duration=audio_duration,
                    word_timings=word_timings.get(bid),
                )

            for text_piece, start, end in captions:
                wrapped = _wrap_cn_subtitle(text_piece, max_chars=28)
                main_srt_lines.append(
                    f"{main_idx}\n{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n{wrapped}\n"
                )
                main_idx += 1
                ass_text = wrapped.replace("\n", r"\N")
                ass_events.append(
                    f"Dialogue: 0,{_fmt_ass_time(start)},{_fmt_ass_time(end)},MainSub,,0,0,0,,{ass_text}"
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

        offset += sc_dur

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
    ffmeta_path = out_dir / "chapters.ffmeta"

    main_srt_path.write_text("\n".join(main_srt_lines), encoding="utf-8")
    note_srt_path.write_text("\n".join(note_srt_lines), encoding="utf-8")
    ass_path.write_text(ass_header + "\n".join(ass_events) + "\n", encoding="utf-8")
    chapters_path.write_text("\n".join(chapters) + "\n", encoding="utf-8")
    ffmeta_path.write_text("\n".join(ffmeta_lines) + "\n", encoding="utf-8")

    return {
        "main_srt": main_srt_path,
        "notes_srt": note_srt_path,
        "ass": ass_path,
        "chapters": chapters_path,
        "ffmeta": ffmeta_path,
    }
