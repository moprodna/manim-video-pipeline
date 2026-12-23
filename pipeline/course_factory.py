"""通用课程工厂（v0.4）：合集连播打包器（mvp bundle）与互动自测课程网页站（mvp build-site）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import av
import yaml

from core.writer import resolve_encoder
from pipeline.composer import SUBTITLE_FILTER_TPL, _run_ffmpeg
from pipeline.env_bootstrap import ensure_ffmpeg
from pipeline.pedagogy_auditor import STAGE_LABELS
from pipeline.tts_engine import generate_subtitles_and_chapters


def _resolve_path(raw: str | Path, base: Path) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (base / p)


def _load_episode_artifacts(ep_cfg: Dict[str, Any], project_root: Path) -> Dict[str, Any]:
    """读取单集的 spec、timeline、渲染视频路径与 48kHz 音频路径。"""
    spec_path = _resolve_path(ep_cfg["spec"], project_root)
    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    if ep_cfg.get("build_dir"):
        bdir = _resolve_path(ep_cfg["build_dir"], project_root)
    else:
        bdir = project_root / "build" / spec["episode_id"]

    timeline_path = bdir / "frames" / "timeline.json"
    rendered_path = bdir / "video" / "rendered_scenes.json"
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    rendered = json.loads(rendered_path.read_text(encoding="utf-8")) if rendered_path.exists() else {}
    return {
        "cfg": ep_cfg,
        "spec": spec,
        "build_dir": bdir,
        "timeline": timeline,
        "rendered": rendered,
    }


def bundle_course(
    course_yaml: Path,
    *,
    project_root: Path,
    encoder: str = "auto",
    burn_subtitles: bool = True,
) -> Dict[str, Any]:
    """按 `course.yaml` 挑选任意分集/场景，以精确帧数与 48kHz 采样点对齐打包合集连播版（带内嵌章节）。"""
    ffmpeg_exe = ensure_ffmpeg()
    resolved_enc = resolve_encoder(encoder, ffmpeg_exe, for_pyav=False)

    course = yaml.safe_load(course_yaml.read_text(encoding="utf-8"))
    out_dir = _resolve_path(course.get("bundle_dir", f"build/{course['course_id']}/bundle"), project_root)
    out_dir.mkdir(parents=True, exist_ok=True)

    merged_spec: Dict[str, Any] = {
        "episode_id": f"{course['course_id']}_bundle",
        "title": course.get("bundle_title") or course.get("title", course["course_id"]),
        "scenes": [],
    }
    merged_timeline: Dict[str, Any] = {"scenes": {}}
    concat_lines: List[str] = []
    audio_inputs: List[str] = []
    audio_filters: List[str] = []
    audio_labels: List[str] = []
    merged_words: Dict[str, List[Dict[str, Any]]] = {}
    missing_audio: List[str] = []
    chapter_count = 0
    total_seconds = 0.0
    a_idx = 0

    for ep_cfg in course.get("episodes", []):
        ep = _load_episode_artifacts(ep_cfg, project_root)
        spec = ep["spec"]
        timeline_scenes = ep["timeline"].get("scenes", {})
        rendered = ep["rendered"]
        bdir: Path = ep["build_dir"]
        selected_names = ep_cfg.get("bundle_scenes")

        ep_title = ep_cfg.get("title") or spec.get("title") or spec["episode_id"]
        scenes_in_ep = spec.get("scenes", [])
        ep_audio_path = bdir / "video" / "synced_voice.m4a"
        durations_path = bdir / "audio" / "durations.json"
        ep_words: Dict[str, List[Dict[str, Any]]] = {}
        if durations_path.exists():
            ep_words = json.loads(durations_path.read_text(encoding="utf-8")).get("word_timings", {})
        ep_offset = 0.0

        for sc in scenes_in_ep:
            cls_name = sc["class_name"]
            sc_rec = timeline_scenes.get(cls_name)
            if not sc_rec:
                continue
            sc_dur = float(sc_rec.get("total_duration", 0.0))

            if selected_names and cls_name not in selected_names:
                ep_offset += sc_dur
                continue

            mp4_raw = rendered.get(cls_name)
            if not mp4_raw or not Path(mp4_raw).exists():
                matches = list((bdir / "manim_media").rglob(f"{cls_name}.mp4"))
                if not matches:
                    raise FileNotFoundError(f"找不到场景视频 `{cls_name}.mp4`（位于 `{bdir}`）")
                mp4_path = matches[0]
            else:
                mp4_path = Path(mp4_raw)

            with av.open(str(mp4_path)) as container:
                vstream = container.streams.video[0]
                fps = float(vstream.average_rate or sc_rec.get("fps", 30))
                frames = int(vstream.frames)
                if frames <= 0:
                    frames = sum(1 for _ in container.decode(video=0))
            exact_dur = frames / fps

            concat_lines.append(f"file '{mp4_path.resolve().as_posix()}'")
            concat_lines.append(f"duration {exact_dur:.8f}")

            # 每个场景都占满自己的时长：音频偏短或缺失时补静音，避免后续场景整体前移
            lbl = f"a{chapter_count}"
            if ep_audio_path.exists():
                audio_inputs.extend(["-i", str(ep_audio_path.resolve())])
                audio_filters.append(
                    f"[{a_idx + 2}:a]aresample=48000,aformat=channel_layouts=stereo,"
                    f"atrim=start={ep_offset:.6f}:duration={exact_dur:.6f},asetpts=PTS-STARTPTS,"
                    f"apad,atrim=duration={exact_dur:.6f}[{lbl}]"
                )
                a_idx += 1
            else:
                missing_audio.append(f"{spec['episode_id']}/{cls_name}")
                audio_filters.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={exact_dur:.6f}[{lbl}]")
            audio_labels.append(f"[{lbl}]")

            unique_scene_name = f"S{chapter_count:03d}_{cls_name}"
            # beat_id 只在单集内唯一，合并时加场景前缀防止跨集字幕互相覆盖
            prefix = f"{unique_scene_name}:"
            sc_copy = dict(sc)
            sc_copy["class_name"] = unique_scene_name
            sc_copy["chapter_title"] = f"{ep_title} · {sc.get('chapter_title', cls_name)}"
            sc_copy["beats"] = [{**b, "id": prefix + b["id"]} for b in sc.get("beats", [])]
            merged_spec["scenes"].append(sc_copy)

            rec_copy = dict(sc_rec)
            rec_copy["total_duration"] = exact_dur
            rec_copy["beats"] = [{**r, "beat_id": prefix + r["beat_id"]} for r in sc_rec.get("beats", [])]
            merged_timeline["scenes"][unique_scene_name] = rec_copy
            for b in sc.get("beats", []):
                merged_words[prefix + b["id"]] = ep_words.get(b["id"], [])

            chapter_count += 1
            total_seconds += exact_dur
            ep_offset += sc_dur

    if not concat_lines:
        raise ValueError("合集连播未匹配到任何已渲染的场景，请检查 course.yaml 配置。")

    concat_txt = out_dir / "concat.txt"
    concat_txt.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
    sub_files = generate_subtitles_and_chapters(
        merged_spec, merged_timeline, out_dir / "subtitles", word_timings=merged_words
    )

    silent_mp4 = out_dir / "silent.mp4"
    silent_part = out_dir / "silent.part.mp4"
    vcodec_args = (
        ["-c:v", "h264_nvenc", "-preset", "p3", "-rc", "constqp", "-qp", "16"]
        if resolved_enc == "nvenc"
        else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17"]
    )
    if burn_subtitles:
        rel_ass = sub_files["ass"].resolve().relative_to(out_dir.resolve()).as_posix()
        _run_ffmpeg(
            [
                ffmpeg_exe,
                "-v",
                "error",
                "-nostdin",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                "concat.txt",
                "-vf",
                SUBTITLE_FILTER_TPL.format(rel_ass=rel_ass),
                *vcodec_args,
                "-pix_fmt",
                "yuv420p",
                "-an",
                "silent.part.mp4",
            ],
            cwd=out_dir,
        )
    else:
        _run_ffmpeg(
            [
                ffmpeg_exe,
                "-v",
                "error",
                "-nostdin",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                "concat.txt",
                "-c:v",
                "copy",
                "-an",
                "silent.part.mp4",
            ],
            cwd=out_dir,
        )
    silent_part.replace(silent_mp4)

    final_mp4 = out_dir / "final.mp4"
    final_part = out_dir / "final.part.mp4"
    if audio_inputs:
        concat_audio = f"{''.join(audio_labels)}concat=n={len(audio_labels)}:v=0:a=1[mix]"
        audio_filters.append(concat_audio)
        _run_ffmpeg(
            [
                ffmpeg_exe,
                "-v",
                "error",
                "-nostdin",
                "-y",
                "-i",
                "silent.mp4",
                "-f",
                "ffmetadata",
                "-i",
                str(sub_files["ffmeta"].resolve()),
                *audio_inputs,
                "-filter_complex",
                ";".join(audio_filters),
                "-map",
                "0:v",
                "-map",
                "[mix]",
                "-map_metadata",
                "1",
                "-map_chapters",
                "1",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                "final.part.mp4",
            ],
            cwd=out_dir,
        )
    else:
        _run_ffmpeg(
            [
                ffmpeg_exe,
                "-v",
                "error",
                "-nostdin",
                "-y",
                "-i",
                "silent.mp4",
                "-f",
                "ffmetadata",
                "-i",
                str(sub_files["ffmeta"].resolve()),
                "-map",
                "0:v",
                "-map_metadata",
                "1",
                "-map_chapters",
                "1",
                "-c:v",
                "copy",
                "-movflags",
                "+faststart",
                "final.part.mp4",
            ],
            cwd=out_dir,
        )
    final_part.replace(final_mp4)

    return {
        "final": final_mp4,
        "chapters": sub_files["chapters"],
        "chapter_count": chapter_count,
        "duration": round(total_seconds, 2),
        "encoder": resolved_enc,
        "missing_audio": missing_audio,
    }


def _normalize_hints(sc: Dict[str, Any]) -> Dict[str, str]:
    """统一抽取三层渐进式自测提示（识别特征 -> 起手提示 -> 完整答案），兼容旧版纯 answer。"""
    raw_hints = sc.get("hints") or {}
    if isinstance(raw_hints, list):
        identify = str(raw_hints[0]) if len(raw_hints) > 0 else ""
        first_step = str(raw_hints[1]) if len(raw_hints) > 1 else ""
        answer = str(raw_hints[2]) if len(raw_hints) > 2 else str(sc.get("answer", ""))
    elif isinstance(raw_hints, dict):
        identify = str(raw_hints.get("identify", ""))
        first_step = str(raw_hints.get("first_step", ""))
        answer = str(raw_hints.get("answer") or sc.get("answer", ""))
    else:
        identify, first_step, answer = "", "", str(sc.get("answer", ""))
    return {"identify": identify, "first_step": first_step, "answer": answer}


def build_course_site(
    course_yaml: Path,
    *,
    project_root: Path,
    pdf_path: Optional[Path] = None,
) -> Path:
    """根据 `course.yaml` 与各集 `timeline.json` 生成 v0.4 离线交互自测课程网页 `index.html`。

    支持：
    - 思考点自动暂停开关（命中 timeline 中的 pause_point 自动暂停并亮起思考提示条）；
    - 三层渐进式自测揭晓（① 识别特征 -> ② 起手提示 -> ③ 完整答案）；
    - 专题 3 秒选法决策速查抽屉（Cheat Sheet）；
    - 教学阶段色标、本步核心原理（why）实时随播展示与 PDF 页码直链。
    """
    course = yaml.safe_load(course_yaml.read_text(encoding="utf-8"))
    site_dir = _resolve_path(course.get("site_dir", f"build/{course['course_id']}"), project_root)
    site_dir.mkdir(parents=True, exist_ok=True)

    episodes_payload: List[Dict[str, Any]] = []
    cheat_sheets: List[Dict[str, Any]] = list(course.get("cheat_sheet") or [])

    for ep_cfg in course.get("episodes", []):
        ep = _load_episode_artifacts(ep_cfg, project_root)
        spec = ep["spec"]
        timeline_scenes = ep["timeline"].get("scenes", {})
        bdir: Path = ep["build_dir"]
        video_file = bdir / "video" / "final.mp4"
        ep_title = ep_cfg.get("title") or spec.get("title") or spec["episode_id"]

        for card in spec.get("cheat_sheet") or (spec.get("pedagogy") or {}).get("cheat_sheet") or []:
            item = dict(card)
            item.setdefault("topic", ep_title)
            cheat_sheets.append(item)

        try:
            rel_video = video_file.resolve().relative_to(site_dir.resolve()).as_posix()
        except ValueError:
            rel_video = video_file.resolve().as_uri()

        chapters: List[Dict[str, Any]] = []
        pause_points: List[Dict[str, Any]] = []
        offset = 0.0
        for sc in spec.get("scenes", []):
            cls_name = sc["class_name"]
            sc_rec = timeline_scenes.get(cls_name)
            if not sc_rec:
                continue
            beat_meta = {b["id"]: b for b in sc.get("beats", [])}
            steps: List[Dict[str, Any]] = []
            for rec in sc_rec.get("beats", []):
                bid = rec["beat_id"]
                meta = beat_meta.get(bid, {})
                stage = str(rec.get("stage") or meta.get("stage") or "").strip().lower()
                stage_cn = STAGE_LABELS.get(stage, "")
                step_title = meta.get("step_title") or meta.get("subtitle") or meta.get("speech", bid)
                at_sec = round(offset + float(rec["start"]), 3)
                is_pause = bool(rec.get("pause_point")) or stage == "checkpoint" or bool(meta.get("pause_seconds"))
                question = str(rec.get("challenge_question") or meta.get("question") or "").strip()

                steps.append(
                    {
                        "id": bid,
                        "at": at_sec,
                        "title": str(step_title)[:38],
                        "stage": stage,
                        "stageLabel": stage_cn,
                        "why": str(meta.get("why", "")).strip(),
                        "page": meta.get("page") or sc.get("page"),
                        "isPause": is_pause,
                        "question": question,
                    }
                )
                if is_pause:
                    p_at = round(offset + float(rec.get("pause_at", rec["end"])), 3)
                    pause_points.append(
                        {
                            "id": f"{cls_name}:{bid}",
                            "at": p_at,
                            "question": question or str(step_title),
                        }
                    )

            hints = _normalize_hints(sc)
            chapters.append(
                {
                    "title": sc.get("chapter_title", cls_name),
                    "tag": sc.get("tag", ep_cfg.get("tag", "主讲")),
                    "start": round(offset, 3),
                    "brief": sc.get("brief") or ep_cfg.get("brief") or spec.get("title", ""),
                    "hints": hints,
                    "steps": steps,
                }
            )
            offset += float(sc_rec.get("total_duration", 0.0))

        episodes_payload.append(
            {
                "title": ep_title,
                "src": rel_video,
                "duration": round(offset, 3),
                "chapters": chapters,
                "pausePoints": pause_points,
            }
        )

    bundle_href = ""
    if course.get("bundle_dir"):
        bundle_file = _resolve_path(course["bundle_dir"], project_root) / "final.mp4"
        if bundle_file.exists():
            try:
                bundle_href = bundle_file.resolve().relative_to(site_dir.resolve()).as_posix()
            except ValueError:
                bundle_href = bundle_file.resolve().as_uri()

    pdf_uri = ""
    raw_pdf = pdf_path or (Path(course["pdf"]) if course.get("pdf") else None)
    if raw_pdf and raw_pdf.exists():
        pdf_uri = raw_pdf.resolve().as_uri()

    meta_json = json.dumps(
        {
            "title": course.get("title", "交互式课程"),
            "subtitle": course.get("subtitle", "Manim Video Pipeline v0.4"),
            "bundleSrc": bundle_href,
            "bundleLabel": course.get("bundle_label", "▶ 合集连播版"),
            "pdf": pdf_uri,
            "cheatSheets": cheat_sheets,
            "episodes": episodes_payload,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")

    target = site_dir / "index.html"
    target.write_text(_COURSE_SITE_TEMPLATE.replace("__DATA__", meta_json), encoding="utf-8")
    return target


_COURSE_SITE_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>课程学习工作台</title>
<style>
:root {
  color-scheme: dark;
  --page: #10161e;
  --surface: #19232f;
  --surface-deep: #131b24;
  --line: #303d4b;
  --ink: #eff5fa;
  --soft: #a6b8c9;
  --accent: #83dbed;
  --gold: #f6cc87;
  --mint: #98d8b0;
  --coral: #f29ca3;
  --active: #203d4d;
  font: 16px/1.6 "Microsoft YaHei UI", "PingFang SC", system-ui, sans-serif;
}
* { box-sizing: border-box; }
body { margin: 0; color: var(--ink); background: var(--page); }
h1, h2, h3, p { margin: 0; }
button, input, select { color: inherit; font: inherit; }
button { border: 0; padding: 0; background: none; cursor: pointer; }
button:disabled { cursor: default; opacity: .38; }
.wrap { width: min(95%, 1540px); margin: auto; }
header { border-bottom: 1px solid var(--line); }
header .wrap { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0 24px; }
.brand { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
h1 { font-size: 1.28rem; padding-block: 16px; }
h1 span { color: var(--accent); font-size: .8em; font-weight: 500; margin-left: .5em; }
.top-btn { text-decoration: none; color: var(--accent); font-size: .86rem; border: 1px solid #395569; border-radius: 7px; padding: 6px 12px; background: var(--surface-deep); }
.top-btn:hover { background: var(--active); }
.toggle-pill { display: inline-flex; align-items: center; gap: 6px; font-size: .85rem; color: var(--soft); border: 1px solid var(--line); border-radius: 7px; padding: 5px 10px; cursor: pointer; user-select: none; }
.toggle-pill input { width: auto; margin: 0; accent-color: var(--gold); }
nav { display: flex; gap: 20px; overflow-x: auto; }
nav button { flex-shrink: 0; color: var(--soft); border-bottom: 3px solid transparent; padding: 18px 0 15px; font-weight: 550; }
nav button[aria-current] { border-color: var(--accent); color: var(--accent); }
main { display: grid; grid-template-columns: minmax(0, 1fr) clamp(305px, 24vw, 375px); gap: 24px; padding-block: 22px; }
.video { container-type: inline-size; }
video { width: 100%; aspect-ratio: 16/9; height: calc(56.25cqw + 60px); object-position: top; display: block; background: #080b0f; border-radius: 10px; }
#pauseBanner { margin-top: 10px; padding: 12px 16px; border-radius: 9px; background: rgba(246,204,135,.13); border: 1.5px solid var(--gold); display: flex; align-items: center; justify-content: space-between; gap: 14px; }
#pauseBanner[hidden] { display: none; }
#pauseBanner strong { color: var(--gold); margin-right: 8px; }
#resumeBtn { background: var(--gold); color: #161920; font-weight: 700; padding: 7px 14px; border-radius: 7px; white-space: nowrap; }
#stepBar { display: flex; align-items: center; gap: 10px; margin-block: 12px; padding-bottom: 12px; border-bottom: 1px solid var(--line); flex-wrap: wrap; }
#stagePill { font-size: .8rem; font-weight: 700; padding: 3px 9px; border-radius: 999px; background: var(--surface); border: 1px solid var(--line); color: var(--gold); }
#stagePill:empty { display: none; }
#page { color: var(--accent); font-size: .88rem; white-space: nowrap; }
#stepTitle { background: var(--page); border: 1px solid var(--line); border-radius: 6px; padding: 5px 10px; max-width: 52%; font-size: .92rem; }
.arrows { margin-left: auto; display: flex; align-items: center; gap: 8px; }
.arrows button { width: 34px; height: 34px; border-radius: 7px; background: var(--surface); border: 1px solid var(--line); }
.arrows button:enabled:hover { color: var(--accent); border-color: var(--accent); }
.num { font: .84rem/1.5 Consolas, monospace; color: var(--soft); white-space: nowrap; }
#whyBar { margin: 0 0 12px; padding: 10px 14px; border-radius: 8px; background: rgba(152,216,176,.09); border-left: 3px solid var(--mint); font-size: .92rem; color: #d8f0e0; }
#whyBar[hidden] { display: none; }
#problem h2 { font-size: 1.18rem; display: flex; align-items: baseline; gap: 10px; }
#tag { color: var(--gold); font-size: .85rem; }
#brief { margin-top: 8px; color: #d3dfe9; line-height: 1.72; }
.hints-stack { margin-top: 14px; display: flex; flex-direction: column; gap: 8px; }
.hint-tier { background: var(--surface-deep); border: 1px solid var(--line); border-radius: 8px; padding: 10px 14px; }
.hint-tier summary { cursor: pointer; font-size: .92rem; font-weight: 600; color: var(--accent); }
.hint-tier.tier-2 summary { color: var(--gold); }
.hint-tier.tier-3 summary { color: var(--mint); }
.hint-tier p { margin-top: 8px; color: #d9e4ee; line-height: 1.7; border-left: 2px solid var(--line); padding-left: 12px; }
aside { background: var(--surface); border: 1px solid var(--line); border-radius: 12px; padding: 18px; align-self: start; }
.heading { display: flex; justify-content: space-between; align-items: center; }
aside input { width: 100%; background: var(--page); border: 1px solid var(--line); border-radius: 7px; padding: 9px 12px; margin-top: 12px; font-size: .9rem; }
#directory { max-height: max(400px, calc(100vh - 245px)); overflow: auto; margin-top: 10px; }
h3 { margin: 14px 0 6px; font-size: .82rem; color: var(--soft); }
.chapter { width: 100%; display: flex; justify-content: space-between; gap: 8px; text-align: left; padding: 10px; border-radius: 6px; font-size: .93rem; }
.chapter:hover { background: #243442; }
.chapter[aria-current] { background: var(--active); color: var(--accent); }
dialog#cheatModal { width: min(92vw, 960px); background: var(--surface); color: var(--ink); border: 1.5px solid var(--line); border-radius: 14px; padding: 22px 24px; }
dialog#cheatModal::backdrop { background: rgba(5, 9, 14, 0.75); }
.modal-head { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--line); padding-bottom: 12px; margin-bottom: 16px; }
.cheat-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(270px, 1fr)); gap: 14px; max-height: 68vh; overflow: auto; }
.cheat-card { background: var(--surface-deep); border: 1px solid var(--line); border-top: 3px solid var(--accent); border-radius: 10px; padding: 14px; display: flex; flex-direction: column; gap: 8px; }
.cheat-card .ctopic { font-size: .78rem; color: var(--soft); }
.cheat-card .ccond { font-size: .92rem; color: var(--accent); font-weight: 700; }
.cheat-card .cmethod { font-size: .95rem; color: var(--ink); font-weight: 600; }
.cheat-card .cpit { font-size: .86rem; color: var(--coral); }
@media (max-width: 860px) { main { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<header>
  <div class="wrap">
    <div class="brand">
      <h1 id="brandTitle"></h1>
      <a id="bundle" class="top-btn" target="_blank" rel="noopener" hidden></a>
      <button id="cheatBtn" class="top-btn" type="button" hidden>📋 3 秒决策速查卡</button>
      <label class="toggle-pill" title="播到思考暂停卡时自动暂停，等你想好再继续">
        <input id="autoPause" type="checkbox" checked> 思考点自动暂停
      </label>
    </div>
    <nav id="nav"></nav>
  </div>
</header>
<main class="wrap">
  <section>
    <div class="video"><video id="video" controls playsinline preload="metadata"></video></div>
    <div id="pauseBanner" hidden>
      <div><strong>🧠 思考时刻</strong><span id="pauseText"></span></div>
      <button id="resumeBtn" type="button">想好了，继续看揭晓 ▶</button>
    </div>
    <div id="stepBar">
      <span id="stagePill"></span>
      <a id="page" target="_blank" rel="noopener" hidden></a>
      <select id="stepTitle" aria-label="选择步骤"></select>
      <div class="arrows">
        <button id="prev" type="button" title="上一步">◀</button>
        <span class="num" id="counter"></span>
        <button id="next" type="button" title="下一步">▶</button>
      </div>
    </div>
    <p id="whyBar" hidden></p>
    <article id="problem">
      <h2><span id="tag"></span><span id="title"></span></h2>
      <p id="brief"></p>
      <div class="hints-stack">
        <details id="hintIdentifyBox" class="hint-tier tier-1" hidden>
          <summary>① 先看题型识别特征（看到哪几个信号定算法）</summary>
          <p id="hintIdentify"></p>
        </details>
        <details id="hintStepBox" class="hint-tier tier-2" hidden>
          <summary>② 卡壳提示：第一步怎么起手</summary>
          <p id="hintStep"></p>
        </details>
        <details id="hintAnswerBox" class="hint-tier tier-3" hidden>
          <summary>③ 完整解答与结论核验</summary>
          <p id="hintAnswer"></p>
        </details>
      </div>
    </article>
  </section>
  <aside>
    <div class="heading"><h2 id="epTitle"></h2><span class="num" id="epDur"></span></div>
    <input id="search" type="search" placeholder="全课检索章节、知识点或步骤...">
    <div id="directory"></div>
  </aside>
</main>
<dialog id="cheatModal">
  <div class="modal-head">
    <h2>📋 专题 3 秒选法决策速查卡</h2>
    <button id="closeCheat" class="top-btn" type="button">关闭</button>
  </div>
  <div id="cheatGrid" class="cheat-grid"></div>
</dialog>
<script>
"use strict";
const data = __DATA__;
const $ = id => document.getElementById(id);
const video = $("video");
document.title = data.title;
$("brandTitle").innerHTML = `${data.title}<span>${data.subtitle}</span>`;
if (data.bundleSrc) { $("bundle").href = data.bundleSrc; $("bundle").textContent = data.bundleLabel; $("bundle").hidden = false; }
if (data.cheatSheets && data.cheatSheets.length) {
  $("cheatBtn").hidden = false;
  const grid = $("cheatGrid");
  for (const item of data.cheatSheets) {
    const card = document.createElement("div");
    card.className = "cheat-card";
    card.innerHTML =
      `<div class="ctopic">${item.topic || ""}</div>` +
      `<div class="ccond">信号：${item.condition || ""}</div>` +
      `<div class="cmethod">选法：${item.method || item.action || ""}</div>` +
      (item.pitfall ? `<div class="cpit">避坑：${item.pitfall}</div>` : "");
    grid.append(card);
  }
  $("cheatBtn").onclick = () => { video.pause(); $("cheatModal").showModal(); };
  $("closeCheat").onclick = () => $("cheatModal").close();
}

let curEp, curCh, curStep, pendingSeek = null;
const triggeredPauses = new Set();
const btnMap = new Map();
const clock = s => `${String(Math.floor(s/60)).padStart(2,"0")}:${String(Math.floor(s%60)).padStart(2,"0")}`;

function renderDir() {
  const q = $("search").value.trim().toLowerCase();
  const dir = $("directory");
  dir.replaceChildren();
  btnMap.clear();
  for (const ep of data.episodes) {
    if (!q && ep !== curEp) continue;
    let shownHeader = false;
    for (const ch of ep.chapters) {
      if (q) {
        const hay = [ep.title, ch.title, ch.brief, ...ch.steps.map(s => s.title)].join(" ").toLowerCase();
        if (!hay.includes(q)) continue;
      }
      if (!shownHeader) {
        const h = document.createElement("h3");
        h.textContent = q ? ep.title : "章节目录";
        dir.append(h);
        shownHeader = true;
      }
      const b = document.createElement("button");
      b.className = "chapter";
      b.innerHTML = `<span>${ch.title}</span><span class="num">${clock(ch.start)}</span>`;
      b.onclick = () => jump(ep, ch);
      dir.append(b);
      btnMap.set(ch, b);
    }
  }
  markCh();
}

function markCh() {
  for (const [ch, b] of btnMap) ch === curCh ? b.setAttribute("aria-current", "true") : b.removeAttribute("aria-current");
}

function setHintTier(boxId, textId, value) {
  const box = $(boxId);
  box.open = false;
  if (value) { $(textId).textContent = value; box.hidden = false; }
  else { box.hidden = true; }
}

function sync(t) {
  if (!curEp) return;
  const chs = curEp.chapters;
  const idx = Math.max(0, chs.findLastIndex(c => c.start <= t));
  const ch = chs[idx];
  if (ch !== curCh) {
    curCh = ch;
    $("tag").textContent = ch.tag ? `[${ch.tag}]` : "";
    $("title").textContent = ch.title;
    $("brief").textContent = ch.brief || "";
    const hints = ch.hints || {};
    setHintTier("hintIdentifyBox", "hintIdentify", hints.identify);
    setHintTier("hintStepBox", "hintStep", hints.first_step);
    setHintTier("hintAnswerBox", "hintAnswer", hints.answer);
    const sel = $("stepTitle");
    sel.replaceChildren();
    for (const st of ch.steps) {
      const opt = document.createElement("option");
      opt.value = st.at;
      opt.textContent = st.stageLabel ? `[${st.stageLabel}] ${st.title}` : st.title;
      sel.append(opt);
    }
    markCh();
  }
  const sIdx = Math.max(0, ch.steps.findLastIndex(s => s.at <= t));
  const st = ch.steps[sIdx];
  if (st && st !== curStep) {
    curStep = st;
    $("stepTitle").selectedIndex = sIdx;
    $("counter").textContent = `${sIdx + 1} / ${ch.steps.length}`;
    $("prev").disabled = sIdx === 0;
    $("next").disabled = sIdx + 1 >= ch.steps.length;
    $("stagePill").textContent = st.stageLabel || "";
    if (st.why) { $("whyBar").textContent = `原理：${st.why}`; $("whyBar").hidden = false; }
    else { $("whyBar").hidden = true; }
    if (st.page) {
      $("page").textContent = `课件第 ${st.page} 页`;
      if (data.pdf) $("page").href = `${data.pdf}#page=${st.page}`;
      $("page").hidden = false;
    } else {
      $("page").hidden = true;
    }
  }
  if ($("autoPause").checked && !video.paused && curEp.pausePoints) {
    for (const pp of curEp.pausePoints) {
      if (!triggeredPauses.has(pp.id) && t >= pp.at - 0.15 && t <= pp.at + 0.45) {
        triggeredPauses.add(pp.id);
        video.pause();
        $("pauseText").textContent = pp.question;
        $("pauseBanner").hidden = false;
        break;
      }
    }
  }
}

function seek(t) {
  $("pauseBanner").hidden = true;
  const target = t === 0 ? 0 : t + 0.03;
  sync(target);
  if (video.readyState === 0) pendingSeek = target;
  else { pendingSeek = null; video.currentTime = target; }
}

function jump(ep, ch) {
  const switched = ep !== curEp;
  triggeredPauses.clear();
  $("pauseBanner").hidden = true;
  if (switched) {
    curEp = ep;
    $("epTitle").textContent = ep.title;
    $("epDur").textContent = clock(ep.duration);
    [...$("nav").children].forEach((b, i) => data.episodes[i] === ep ? b.setAttribute("aria-current", "true") : b.removeAttribute("aria-current"));
    video.src = ep.src;
    video.load();
  }
  if (switched || $("search").value) { $("search").value = ""; renderDir(); }
  seek(ch.start);
}

for (const ep of data.episodes) {
  const b = document.createElement("button");
  b.textContent = ep.title;
  b.onclick = () => jump(ep, ep.chapters[0]);
  $("nav").append(b);
}
$("resumeBtn").onclick = () => { $("pauseBanner").hidden = true; video.play().catch(() => {}); };
video.addEventListener("loadedmetadata", () => { if (pendingSeek !== null) { video.currentTime = pendingSeek; pendingSeek = null; } });
["timeupdate", "seeked"].forEach(ev => video.addEventListener(ev, () => { if (pendingSeek === null) sync(video.currentTime); }));
$("prev").onclick = () => { const s = curCh.steps[curCh.steps.indexOf(curStep) - 1]; if (s) seek(s.at); };
$("next").onclick = () => { const s = curCh.steps[curCh.steps.indexOf(curStep) + 1]; if (s) seek(s.at); };
$("stepTitle").onchange = e => seek(Number(e.target.value));
$("search").oninput = renderDir;
if (data.episodes.length) jump(data.episodes[0], data.episodes[0].chapters[0]);
</script>
</body>
</html>"""
