"""运行环境自举：自动探测/注入 FFmpeg，并检查 ManimCE、NVENC 硬编、MiKTeX 与 Node 状态。"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Dict


def ensure_ffmpeg() -> str:
    """确保当前进程与子进程 PATH 中存在可用的 ffmpeg.exe。"""
    existing = shutil.which("ffmpeg")
    if existing:
        return existing

    try:
        import imageio_ffmpeg  # type: ignore

        src = Path(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception as exc:
        raise RuntimeError(
            "未检测到系统 FFmpeg，且无法导入 imageio-ffmpeg。请执行 `uv sync` 安装依赖。"
        ) from exc

    scripts_dir = Path(sys.executable).parent
    target_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    target = scripts_dir / target_name
    if not target.exists():
        shutil.copy2(src, target)

    os.environ["PATH"] = f"{scripts_dir}{os.pathsep}{os.environ.get('PATH', '')}"
    return str(target)


def check_environment() -> Dict[str, str]:
    """返回本地依赖、硬件编码器与混合板书工具自检结果。"""
    ffmpeg_path = ""
    nvenc_status = "UNAVAILABLE"
    try:
        ffmpeg_path = ensure_ffmpeg()
        from core.writer import probe_nvenc_ffmpeg, probe_nvenc_pyav

        ff_ok = probe_nvenc_ffmpeg(ffmpeg_path)
        av_ok = probe_nvenc_pyav()
        if ff_ok and av_ok:
            nvenc_status = "READY (FFmpeg + PyAV h264_nvenc)"
        elif ff_ok:
            nvenc_status = "PARTIAL (FFmpeg h264_nvenc only)"
        else:
            nvenc_status = "CPU fallback (libx264)"
    except Exception as exc:
        ffmpeg_path = f"MISSING ({exc})"

    manim_ver = "NOT INSTALLED"
    try:
        import manim  # type: ignore

        manim_ver = getattr(manim, "__version__", "installed")
    except Exception:
        pass

    return {
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "manim": manim_ver,
        "ffmpeg": ffmpeg_path,
        "nvenc": nvenc_status,
        "latex": shutil.which("latex") or "NOT FOUND",
        "dvisvgm": shutil.which("dvisvgm") or "NOT FOUND",
        "node": shutil.which("node") or "NOT FOUND (仅混合板书模式需要)",
    }
