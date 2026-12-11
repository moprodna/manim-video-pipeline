"""2026 改良版 ManimCE 自动化教学视频生产流水线 CLI（命令名: mvp）。"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml
from rich.console import Console
from rich.table import Table

from pipeline.composer import compose_final_video
from pipeline.env_bootstrap import check_environment, ensure_ffmpeg
from pipeline.math_verifier import verify_spec
from pipeline.tts_engine import PACING_PRESETS, generate_episode_tts, generate_subtitles_and_chapters
from pipeline.visual_qa import run_visual_qa

console = Console()
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_spec(spec_path: Path) -> Dict[str, Any]:
    if not spec_path.exists():
        raise FileNotFoundError(f"找不到分镜 Spec 文件: {spec_path}")
    return yaml.safe_load(spec_path.read_text(encoding="utf-8"))


def _episode_build_dir(spec: Dict[str, Any]) -> Path:
    return PROJECT_ROOT / "build" / spec["episode_id"]


def _quality_flag(q: str) -> str:
    return {"l": "-ql", "m": "-qm", "h": "-qh", "k": "-qk"}.get(q.lower(), "-ql")


def _quality_folder(q: str) -> str:
    return {"l": "480p15", "m": "720p30", "h": "1080p60", "k": "2160p60"}.get(q.lower(), "480p15")


def cmd_doctor(_args: argparse.Namespace) -> int:
    info = check_environment()
    table = Table(title="Manim Video Pipeline 环境自检")
    table.add_column("组件", style="cyan")
    table.add_column("状态 / 路径", style="green")
    for k, v in info.items():
        table.add_row(k, v)
    console.print(table)
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    spec = _load_spec(Path(args.spec))
    bdir = _episode_build_dir(spec)
    report = verify_spec(spec, bdir / "reports" / "math_verify_report.json")

    table = Table(title=f"SymPy 数学真值验算 — {spec['episode_id']}")
    table.add_column("ID", style="cyan")
    table.add_column("描述")
    table.add_column("状态")
    table.add_column("详情")
    for item in report["symbolic_checks"]:
        status = "[green]PASS[/green]" if item["passed"] else "[red]FAIL[/red]"
        table.add_row(item["id"], item["description"], status, item["detail"])
    console.print(table)

    issues = report["latex_audit_issues"]
    if issues:
        itable = Table(title="LaTeX 公式笔误静态审计发现")
        itable.add_column("级别")
        itable.add_column("节拍")
        itable.add_column("问题说明")
        for iss in issues:
            sev = "[red]ERROR[/red]" if iss["severity"] == "error" else "[yellow]WARN[/yellow]"
            itable.add_row(sev, iss["beat_id"], iss["message"])
        console.print(itable)
    else:
        console.print("[green]LaTeX 静态笔误审计：0 处异常[/green]")

    return 0 if report["passed"] else 2


def cmd_tts(args: argparse.Namespace) -> int:
    spec = _load_spec(Path(args.spec))
    bdir = _episode_build_dir(spec)
    pacing = getattr(args, "pacing", "standard")
    payload = generate_episode_tts(
        spec,
        bdir / "audio",
        force=getattr(args, "force", False) or (pacing != "standard"),
        pacing=pacing,
    )

    table = Table(title=f"TTS 数学口语配音生成完成（引擎: {payload['engine']} | 节奏: {pacing}）")
    table.add_column("Beat ID", style="cyan")
    table.add_column("时长 (s)", justify="right")
    table.add_column("朗读预处理稿")
    for rec in payload["records"]:
        table.add_row(rec["beat_id"], f"{rec['duration']:.2f}", rec["spoken_text"][:55])
    console.print(table)
    return 0


def _find_rendered_mp4(media_dir: Path, scene_file_stem: str, class_name: str, q: str) -> Path:
    expected = media_dir / "videos" / scene_file_stem / _quality_folder(q) / f"{class_name}.mp4"
    if expected.exists():
        return expected
    # 回退扫描
    matches = list(media_dir.glob(f"videos/{scene_file_stem}/**/{class_name}.mp4"))
    if matches:
        return matches[0]
    raise FileNotFoundError(f"未找到渲染输出视频: {expected}")


def cmd_render(args: argparse.Namespace) -> int:
    ensure_ffmpeg()
    spec = _load_spec(Path(args.spec))
    bdir = _episode_build_dir(spec)
    media_dir = bdir / "manim_media"
    timeline_path = bdir / "frames" / "timeline.json"
    durations_path = bdir / "audio" / "durations.json"

    if timeline_path.exists():
        timeline_path.unlink()

    scene_file = PROJECT_ROOT / spec["scene_file"]
    if not scene_file.exists():
        raise FileNotFoundError(f"找不到场景脚本: {scene_file}")

    pacing = getattr(args, "pacing", "standard")
    breath_scale = PACING_PRESETS.get(pacing, PACING_PRESETS["standard"])["breath_scale"]
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{PROJECT_ROOT}{os.pathsep}{env.get('PYTHONPATH', '')}"
    env["MVP_DURATIONS_JSON"] = str(durations_path)
    env["MVP_TIMELINE_JSON"] = str(timeline_path)
    env["MVP_BREATH_SCALE"] = str(breath_scale)

    q_flag = _quality_flag(args.quality)
    rendered_map: Dict[str, str] = {}

    for sc in spec.get("scenes", []):
        cls_name = sc["class_name"]
        console.print(f"[bold cyan]正在渲染场景[/bold cyan] `{cls_name}`（画质 `{q_flag}`）...")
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
        proc = subprocess.run(cmd, env=env, cwd=str(PROJECT_ROOT))
        if proc.returncode != 0:
            console.print(f"[red]场景 {cls_name} 渲染失败（退出码 {proc.returncode}）[/red]")
            return proc.returncode
        mp4 = _find_rendered_mp4(media_dir, scene_file.stem, cls_name, args.quality)
        rendered_map[cls_name] = str(mp4)
        console.print(f"[green]渲染完成：[/green]{mp4}")

    (bdir / "video").mkdir(parents=True, exist_ok=True)
    (bdir / "video" / "rendered_scenes.json").write_text(
        json.dumps(rendered_map, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0


def cmd_qa(args: argparse.Namespace) -> int:
    spec = _load_spec(Path(args.spec))
    bdir = _episode_build_dir(spec)
    timeline = json.loads((bdir / "frames" / "timeline.json").read_text(encoding="utf-8"))
    rendered_raw = json.loads((bdir / "video" / "rendered_scenes.json").read_text(encoding="utf-8"))
    scene_videos = {k: Path(v) for k, v in rendered_raw.items()}

    summary = run_visual_qa(
        spec=spec,
        timeline=timeline,
        scene_videos=scene_videos,
        frames_dir=bdir / "frames",
        report_dir=bdir / "reports",
    )

    console.print(
        f"[bold]Visual QA 完成：[/bold]共抽取 {summary['total_frames']} 帧，"
        f"[green]PASS {summary['passed']}[/green] / [yellow]WARN {summary['warnings']}[/yellow]"
    )
    console.print(f"审片总览图：{summary['contact_sheet']}")
    console.print(f"详细报告：{bdir / 'reports' / 'visual_qa_report.md'}")
    return 0


def cmd_compose(args: argparse.Namespace) -> int:
    spec = _load_spec(Path(args.spec))
    bdir = _episode_build_dir(spec)
    timeline = json.loads((bdir / "frames" / "timeline.json").read_text(encoding="utf-8"))
    rendered_raw = json.loads((bdir / "video" / "rendered_scenes.json").read_text(encoding="utf-8"))
    scene_videos = [Path(rendered_raw[sc["class_name"]]) for sc in spec.get("scenes", [])]

    sub_files = generate_subtitles_and_chapters(spec, timeline, bdir / "subtitles")
    outputs = compose_final_video(
        spec=spec,
        timeline=timeline,
        scene_videos=scene_videos,
        audio_dir=bdir / "audio",
        ass_path=sub_files["ass"],
        build_root=bdir,
        burn_subtitles=not getattr(args, "no_subs", False),
    )
    console.print("[bold green]成片合成完成！[/bold green]")
    console.print(f"  发布版成片（双轨硬字幕 + -14 LUFS）: {outputs['final']}")
    console.print(f"  纯净母版（无字幕）:                 {outputs['master_clean']}")
    console.print(f"  B 站章节时间轴:                     {sub_files['chapters']}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    if not args.skip_verify:
        rc = cmd_verify(args)
        if rc != 0:
            console.print("[red]数学真值或公式审计未通过，已阻断渲染。修复后重试或传 --skip-verify。[/red]")
            return rc
    if cmd_tts(args) != 0:
        return 1
    if cmd_render(args) != 0:
        return 1
    if cmd_qa(args) != 0:
        return 1
    return cmd_compose(args)


def cmd_new_episode(args: argparse.Namespace) -> int:
    ep_id = args.episode_id
    title = args.title or ep_id
    spec_path = PROJECT_ROOT / "specs" / f"{ep_id}.yaml"
    scene_path = PROJECT_ROOT / "scenes" / f"{ep_id}.py"
    if spec_path.exists() or scene_path.exists():
        console.print(f"[red]目标分集已存在：{spec_path} 或 {scene_path}[/red]")
        return 1

    spec_tpl = f"""episode_id: {ep_id}
title: "{title}"
scene_file: "scenes/{ep_id}.py"

math_conventions:
  primary_var: "z"

tts:
  voice: "zh-CN-YunxiNeural"
  rate: "-5%"
  pronunciation_map: {{}}

math_checks:
  - id: "sample_check"
    kind: "equality"
    description: "示例恒等式验算"
    lhs: "(x + y)**2"
    rhs: "x**2 + 2*x*y + y**2"

scenes:
  - class_name: "IntroScene"
    chapter_title: "核心直观引入"
    beats:
      - id: "b01_intro"
        speech: "大家好，今天我们用几何直观来理解 {title}。"
        top_note: "无 BGM 高密度可视化版"
        formulas:
          - "\\\\oint_l f(z)\\\\,\\\\mathrm{{d}}z = 0"
"""
    scene_tpl = f'''"""分集场景脚本：{title}"""

from manim import MathTex, Write

from core.synced_scene import SyncedMathScene
from core.theme import build_three_layer_grid, make_formula_card


class IntroScene(SyncedMathScene):
    episode_id = "{ep_id}"

    def construct(self) -> None:
        self.camera.frame.scale(1.2)
        grid_group, *_ = build_three_layer_grid(x_range=(-10, 10), y_range=(-6, 6), fine_step=0.5)
        self.add(grid_group)

        eq = MathTex(r"\\oint_l f(z)\\,\\mathrm{{d}}z = 0", font_size=64)
        card, *_ = make_formula_card(eq)
        self.play_beat("b01_intro", Write(card), breath_time=1.0)
'''
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    scene_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(spec_tpl, encoding="utf-8")
    scene_path.write_text(scene_tpl, encoding="utf-8")
    console.print(f"[green]已生成新分集模板：[/green]\n  Spec:  {spec_path}\n  Scene: {scene_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mvp", description="2026 改良版 ManimCE 自动化教学视频流水线")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="检测 Python / ManimCE / MiKTeX / FFmpeg 环境").set_defaults(func=cmd_doctor)

    p_new = sub.add_parser("new-episode", help="脚手架创建新分集 Spec 与 Scene")
    p_new.add_argument("episode_id", help="分集唯一 ID，例如 ep02_laurent")
    p_new.add_argument("--title", default="", help="分集标题")
    p_new.set_defaults(func=cmd_new_episode)

    for name, help_text, fn in [
        ("verify", "运行 SymPy 符号真值验算与 LaTeX 笔误静态审计", cmd_verify),
        ("tts", "运行数学口语预处理与 TTS 语音合成", cmd_tts),
        ("render", "按真实配音时长驱动 ManimCE 渲染分场景", cmd_render),
        ("qa", "抽取关键帧、运行安全区冲突硬检并生成 Contact Sheet", cmd_qa),
        ("compose", "合成 -14 LUFS 音频、双轨硬字幕成片与 B 站章节表", cmd_compose),
        ("run", "一键执行 Verify → TTS → Render → QA → Compose 全链路", cmd_run),
    ]:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("spec", help="分镜 Spec YAML 路径，例如 specs/ep01_cauchy_demo.yaml")
        if name in ("tts", "render", "run"):
            p.add_argument(
                "--pacing",
                default="standard",
                choices=["fast", "standard", "slow"],
                help="节奏档位: fast(快节奏高效版)/standard(标准)/slow(精学慢速留白版)",
            )
        if name in ("tts", "run"):
            p.add_argument("--force", action="store_true", help="强制重新合成全部音频")
        if name in ("render", "run"):
            p.add_argument("-q", "--quality", default="l", choices=["l", "m", "h", "k"], help="渲染画质: l(480p)/m(720p)/h(1080p)/k(4K)")
        if name in ("compose", "run"):
            p.add_argument("--no-subs", action="store_true", help="不烧录硬字幕")
        if name == "run":
            p.add_argument("--skip-verify", action="store_true", help="跳过数学校验直接渲染")
        p.set_defaults(func=fn)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    raise SystemExit(args.func(args))


if __name__ == "__main__":
    main()
