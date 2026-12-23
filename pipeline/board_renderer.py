"""通用 HTML/CSS + Playwright 混合板书渲染调度器。"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


def render_html_boards(
    boards_spec_path: Path,
    *,
    project_root: Path,
    only_keys: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """根据 `boards.yaml` 调用 Node + Playwright 渲染 1920x1080 PNG 底板与 `layout.json`。"""
    node_exe = shutil.which("node")
    if not node_exe:
        raise RuntimeError("未检测到 `node`，请先安装 Node.js（用于运行 Playwright HTML 板书渲染器）。")

    spec = yaml.safe_load(boards_spec_path.read_text(encoding="utf-8")) or {}
    out_raw = spec.get("output_dir")
    if out_raw:
        out_dir = Path(out_raw)
        if not out_dir.is_absolute():
            out_dir = project_root / out_dir
    else:
        ep_id = spec.get("episode_id", boards_spec_path.stem)
        out_dir = project_root / "build" / ep_id / "boards"

    css_raw = spec.get("css")
    if css_raw:
        css_path = Path(css_raw)
        if not css_path.is_absolute():
            css_path = project_root / css_path
    else:
        css_path = TEMPLATES_DIR / "default_board.css"

    out_dir.mkdir(parents=True, exist_ok=True)
    payload_file = out_dir / "_board_job.json"
    job = {
        "output_dir": str(out_dir.resolve()),
        "css_path": str(css_path.resolve()),
        "boards": spec.get("boards", []),
        "only_keys": only_keys or [],
    }
    payload_file.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")

    runner = TEMPLATES_DIR / "board_runner.mjs"
    proc = subprocess.run(
        [node_exe, str(runner), str(payload_file)],
        cwd=str(project_root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    payload_file.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Playwright 混合板书渲染失败:\n{proc.stderr or proc.stdout}")

    last_line = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()][-1]
    summary = json.loads(last_line)
    summary["output_dir"] = str(out_dir)
    summary["layout_json"] = str(out_dir / "layout.json")
    return summary
