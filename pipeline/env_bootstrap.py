"""运行环境自举：自动探测/注入 FFmpeg 并检查 ManimCE 与 MiKTeX 就绪状态。"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Dict


def ensure_ffmpeg() -> str:
    """确保当前进程与子进程 PATH 中存在可用的 ffmpeg.exe。

    若系统未安装全局 FFmpeg，自动从 imageio-ffmpeg 提取便携版并在当前
    虚拟环境 Scripts 目录下准备标准命名 `ffmpeg.exe`，供 Manim 与合成器直接调用。
    """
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
    """返回本地依赖自检结果。"""
    ffmpeg_path = ""
    try:
        ffmpeg_path = ensure_ffmpeg()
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
        "latex": shutil.which("latex") or "NOT FOUND",
        "dvisvgm": shutil.which("dvisvgm") or "NOT FOUND",
    }
