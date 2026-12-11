"""自动化视觉质检引擎（Visual QA）：精准抽帧 + 安全区/遮挡硬检 + Contact Sheet 审片总览图。"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from PIL import Image, ImageDraw

from pipeline.env_bootstrap import ensure_ffmpeg


def _extract_frame(video_path: Path, timestamp: float, out_png: Path, ffmpeg_exe: str) -> bool:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-ss",
            f"{max(0.0, timestamp):.3f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(out_png),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return proc.returncode == 0 and out_png.exists()


def _analyze_frame(png_path: Path, has_top_note: bool) -> Dict[str, Any]:
    """计算机视觉确定性硬检：空帧、四边裁切溢出、底部字幕区/顶部注释区公式冲突。"""
    img = Image.open(png_path).convert("RGB")
    arr = np.asarray(img, dtype=np.float32)
    h, w, _ = arr.shape
    luma = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]

    mean_luma = float(luma.mean())
    # 过滤掉低亮度网格（通常亮度 < 110），只捕获高亮度前景文字/公式/强路径
    bright_mask = luma > 175.0

    # 四边 2.5% 安全带溢出检测
    my = max(4, int(h * 0.025))
    mx = max(4, int(w * 0.025))
    edge_mask = np.zeros_like(bright_mask, dtype=bool)
    edge_mask[:my, :] = True
    edge_mask[-my:, :] = True
    edge_mask[:, :mx] = True
    edge_mask[:, -mx:] = True
    edge_bleed_ratio = float((bright_mask & edge_mask).sum() / max(1, edge_mask.sum()))

    # 底部 13% 硬字幕安全区冲突检测
    bot_zone = bright_mask[int(h * 0.87) :, int(w * 0.12) : int(w * 0.88)]
    bottom_overlap_ratio = float(bot_zone.mean())

    # 顶部 10% 注释轨安全区冲突检测
    top_zone = bright_mask[: int(h * 0.10), int(w * 0.12) : int(w * 0.88)]
    top_overlap_ratio = float(top_zone.mean())

    warnings: List[str] = []
    if mean_luma < 2.0:
        warnings.append("疑似纯黑空帧（平均亮度过低）")
    if edge_bleed_ratio > 0.015:
        warnings.append(f"边缘溢出风险（四边高亮相素占比 {edge_bleed_ratio:.2%}），请检查公式或标签是否贴边裁切")
    if bottom_overlap_ratio > 0.022:
        warnings.append(f"底部字幕区冲突风险（底部高亮公式占比 {bottom_overlap_ratio:.2%}），建议将底部公式上移")
    if has_top_note and top_overlap_ratio > 0.022:
        warnings.append(f"顶部注释轨冲突风险（顶部高亮相素占比 {top_overlap_ratio:.2%}），建议下移顶部内容")

    return {
        "resolution": f"{w}x{h}",
        "mean_luma": round(mean_luma, 2),
        "edge_bleed_ratio": round(edge_bleed_ratio, 4),
        "bottom_overlap_ratio": round(bottom_overlap_ratio, 4),
        "top_overlap_ratio": round(top_overlap_ratio, 4),
        "status": "PASS" if not warnings else "WARN",
        "warnings": warnings,
    }


def _build_contact_sheet(frame_items: List[Dict[str, Any]], out_path: Path, cols: int = 3) -> None:
    """将所有抽取的 checkpoint 帧拼成一张高可读性审片总览图。"""
    if not frame_items:
        return
    tile_w, tile_h = 480, 270
    header_h = 34
    rows = math.ceil(len(frame_items) / cols)
    canvas = Image.new("RGB", (cols * tile_w, rows * (tile_h + header_h)), (18, 20, 28))
    draw = ImageDraw.Draw(canvas)

    for idx, item in enumerate(frame_items):
        r, c = divmod(idx, cols)
        x0 = c * tile_w
        y0 = r * (tile_h + header_h)
        status_color = (80, 220, 120) if item["analysis"]["status"] == "PASS" else (255, 190, 60)
        label = f"[{item['analysis']['status']}] {item['beat_id']} @ {item['checkpoint']}s"
        draw.rectangle([x0, y0, x0 + tile_w - 1, y0 + header_h], fill=(28, 32, 46))
        draw.text((x0 + 10, y0 + 10), label, fill=status_color)

        thumb = Image.open(item["png_path"]).convert("RGB").resize((tile_w, tile_h), Image.Resampling.LANCZOS)
        canvas.paste(thumb, (x0, y0 + header_h))

    canvas.save(out_path)


def run_visual_qa(
    spec: Dict[str, Any],
    timeline: Dict[str, Any],
    scene_videos: Dict[str, Path],
    frames_dir: Path,
    report_dir: Path,
) -> Dict[str, Any]:
    """执行全集 checkpoint 抽帧、CV 安全区硬检、生成审片 Contact Sheet 与多模态审稿报告。"""
    ffmpeg_exe = ensure_ffmpeg()
    frames_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)

    beat_meta: Dict[str, Dict[str, Any]] = {}
    for sc in spec.get("scenes", []):
        for b in sc.get("beats", []):
            beat_meta[b["id"]] = b

    results: List[Dict[str, Any]] = []
    for sc in spec.get("scenes", []):
        sc_name = sc["class_name"]
        video_path = scene_videos.get(sc_name)
        sc_data = timeline.get("scenes", {}).get(sc_name)
        if not video_path or not video_path.exists() or not sc_data:
            continue

        for rec in sc_data.get("beats", []):
            cp = rec.get("checkpoint")
            if cp is None:
                continue
            bid = rec["beat_id"]
            out_png = frames_dir / f"{sc_name}_{bid}.png"
            ok = _extract_frame(video_path, float(cp), out_png, ffmpeg_exe)
            if not ok:
                continue
            has_note = bool(beat_meta.get(bid, {}).get("top_note", "").strip())
            analysis = _analyze_frame(out_png, has_top_note=has_note)
            results.append(
                {
                    "scene": sc_name,
                    "beat_id": bid,
                    "checkpoint": cp,
                    "png_path": str(out_png),
                    "analysis": analysis,
                }
            )

    contact_sheet = frames_dir / "contact_sheet.png"
    _build_contact_sheet(results, contact_sheet)

    warn_count = sum(1 for r in results if r["analysis"]["status"] != "PASS")
    summary = {
        "episode_id": spec.get("episode_id", "unknown"),
        "total_frames": len(results),
        "passed": len(results) - warn_count,
        "warnings": warn_count,
        "contact_sheet": str(contact_sheet),
        "frames": results,
    }
    (report_dir / "visual_qa_report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    md_lines = [
        f"# 视觉自动质检报告（{spec.get('episode_id')}）",
        "",
        f"- **抽帧总数**：{len(results)} 帧",
        f"- **自动硬检通过**：{len(results) - warn_count} 帧 | **需人工/审美模型复核**：{warn_count} 帧",
        f"- **审片总览图**：`{contact_sheet}`",
        "",
        "| 场景 | 节拍 ID | 抽帧时刻 | 状态 | 平均亮度 | 边缘溢出 | 底部字幕冲突 | 提示信息 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in results:
        a = r["analysis"]
        msg = "；".join(a["warnings"]) if a["warnings"] else "布局安全"
        md_lines.append(
            f"| `{r['scene']}` | `{r['beat_id']}` | `{r['checkpoint']}s` | **{a['status']}** | {a['mean_luma']} | {a['edge_bleed_ratio']:.2%} | {a['bottom_overlap_ratio']:.2%} | {msg} |"
        )
    md_lines.extend(
        [
            "",
            "## 下一步：提交多模态审美模型复核（Opus / Gemini）",
            "将 `frames/contact_sheet.png` 及状态为 `WARN` 的单帧原图，配合 `prompts/03_visual_reviewer.md` 模板一起发送给多模态模型，获取精确的 Manim 坐标与字号微调补丁。",
        ]
    )
    (report_dir / "visual_qa_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return summary
