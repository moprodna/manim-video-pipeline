"""2026 课程工厂版 ManimCE 自动化教学视频生产流水线 CLI（命令名: mvp）。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict

import yaml
from rich.console import Console
from rich.table import Table

from pipeline.board_renderer import render_html_boards
from pipeline.composer import compose_final_video
from pipeline.course_factory import build_course_site, bundle_course
from pipeline.env_bootstrap import check_environment
from pipeline.math_verifier import verify_spec
from pipeline.pedagogy_auditor import STAGE_LABELS, audit_pedagogy
from pipeline.renderer import render_episode_scenes
from pipeline.tts_engine import PACING_PRESETS, generate_episode_tts, generate_subtitles_and_chapters
from pipeline.visual_qa import run_final_subtitled_qa, run_visual_qa

console = Console()
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_spec(spec_path: Path) -> Dict[str, Any]:
    if not spec_path.exists():
        raise FileNotFoundError(f"找不到分镜 Spec 文件: {spec_path}")
    return yaml.safe_load(spec_path.read_text(encoding="utf-8"))


def _episode_build_dir(spec: Dict[str, Any]) -> Path:
    return PROJECT_ROOT / "build" / spec["episode_id"]


def cmd_doctor(_args: argparse.Namespace) -> int:
    info = check_environment()
    table = Table(title="Manim Video Pipeline v0.3 环境自检")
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

    ped_report = audit_pedagogy(spec, bdir / "reports")
    _print_pedagogy_summary(ped_report)
    strict_ped = getattr(args, "strict_pedagogy", False) or ped_report["strict"]
    ped_ok = ped_report["passed"] and (
        not strict_ped or not [i for i in ped_report["issues"] if i["severity"] in ("error", "warn")]
    )

    if not report["passed"]:
        return 2
    if not ped_ok:
        console.print("[red]教学设计结构审计未通过严格闸门（查看 reports/pedagogy_report.md）。[/red]")
        return 3
    return 0


def _print_pedagogy_summary(ped: Dict[str, Any]) -> None:
    score_color = "green" if ped["score"] >= 80 else ("yellow" if ped["score"] >= 60 else "red")
    arc_str = " | ".join(f"{STAGE_LABELS[k]}:{v}" for k, v in ped["stage_counts"].items())
    console.print(
        f"[bold]教学设计结构审计：[/bold]健康分 [{score_color}]{ped['score']}/100[/{score_color}]"
        f"（原理覆盖 {ped['reasoning_coverage']:.0%} | 思考暂停 {ped['checkpoint_count']} 处 | 5幕: {arc_str}）"
    )
    if ped["issues"]:
        ptable = Table(title="教学设计改进建议")
        ptable.add_column("级别")
        ptable.add_column("维度", style="cyan")
        ptable.add_column("位置")
        ptable.add_column("诊断")
        for iss in ped["issues"]:
            color = {"error": "red", "warn": "yellow", "info": "blue"}.get(iss["severity"], "white")
            ptable.add_row(f"[{color}]{iss['severity'].upper()}[/{color}]", iss["category"], iss["location"], iss["message"])
        console.print(ptable)


def cmd_audit_pedagogy(args: argparse.Namespace) -> int:
    spec = _load_spec(Path(args.spec))
    bdir = _episode_build_dir(spec)
    ped = audit_pedagogy(spec, bdir / "reports")
    _print_pedagogy_summary(ped)
    console.print(f"详细报告：{bdir / 'reports' / 'pedagogy_report.md'}")
    strict = getattr(args, "strict_pedagogy", False) or ped["strict"]
    if strict and any(i["severity"] in ("error", "warn") for i in ped["issues"]):
        return 3
    return 0 if ped["passed"] else 3


def cmd_tts(args: argparse.Namespace) -> int:
    spec = _load_spec(Path(args.spec))
    bdir = _episode_build_dir(spec)
    pacing = getattr(args, "pacing", "standard")
    payload = generate_episode_tts(
        spec,
        bdir / "audio",
        force=getattr(args, "force", False),
        pacing=pacing,
        strict=getattr(args, "strict_tts", False),
        concurrency=getattr(args, "concurrency", 4),
    )

    table = Table(
        title=f"TTS 配音完成（引擎: {payload['engine']} | 节奏: {pacing} | 缓存命中: {payload['cache_hits']}）"
    )
    table.add_column("Beat ID", style="cyan")
    table.add_column("时长 (s)", justify="right")
    table.add_column("词时间戳", justify="right")
    table.add_column("缓存")
    table.add_column("朗读预处理稿")
    for rec in payload["records"]:
        hit = "[green]HIT[/green]" if rec.get("cached") else "[cyan]NEW[/cyan]"
        table.add_row(
            rec["beat_id"],
            f"{rec['duration']:.2f}",
            str(rec.get("word_count", 0)),
            hit,
            rec["spoken_text"][:50],
        )
    console.print(table)
    if payload.get("fallback_beats"):
        console.print(
            f"[bold yellow]警告：以下节拍降级使用了 Windows 离线语音（如需严格拦截请加 --strict-tts）："
            f"{', '.join(payload['fallback_beats'])}[/bold yellow]"
        )
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    spec_path = Path(args.spec)
    spec = _load_spec(spec_path)
    bdir = _episode_build_dir(spec)
    pacing = getattr(args, "pacing", "standard")
    breath_scale = PACING_PRESETS.get(pacing, PACING_PRESETS["standard"])["breath_scale"]
    fast_writer = not getattr(args, "legacy_renderer", False)
    workers = getattr(args, "workers", 1)
    encoder = getattr(args, "encoder", "auto")

    console.print(
        f"[bold cyan]开始渲染[/bold cyan] `{spec['episode_id']}`"
        f"（画质 `-{args.quality}` | 写入器 `{'SingleStream' if fast_writer else 'ManimCLI'}` | 并行 `{workers}`）..."
    )

    def _on_done(res: Dict[str, Any]) -> None:
        dur = res["actual_frames"] / max(1, res["fps"])
        console.print(
            f"  [green]✓[/green] `{res['class_name']}` -> {res['actual_frames']} 帧 ({dur:.2f}s @ {res['fps']}fps)"
        )

    result = render_episode_scenes(
        project_root=PROJECT_ROOT,
        spec_path=spec_path,
        spec=spec,
        build_dir=bdir,
        quality=args.quality,
        breath_scale=breath_scale,
        encoder=encoder,
        workers=workers,
        fast_writer=fast_writer,
        on_scene_done=_on_done,
    )
    console.print(f"[green]全部场景渲染完成[/green]（实际编码器: `{result['encoder']}`）")
    for warn in result.get("drift_warnings", []):
        console.print(f"[yellow]帧对齐提醒：{warn}[/yellow]")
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
        f"[bold]双轨 Visual QA 完成（像素 + 几何包围盒）：[/bold]共 {summary['total_frames']} 帧，"
        f"[green]PASS {summary['passed']}[/green] / [yellow]WARN {summary['warnings']}[/yellow]"
    )
    console.print(f"  审片总览图：{summary['contact_sheet']}")
    console.print(f"  详细报告：  {bdir / 'reports' / 'visual_qa_report.md'}")
    return 0


def cmd_compose(args: argparse.Namespace) -> int:
    spec = _load_spec(Path(args.spec))
    bdir = _episode_build_dir(spec)
    timeline = json.loads((bdir / "frames" / "timeline.json").read_text(encoding="utf-8"))
    rendered_raw = json.loads((bdir / "video" / "rendered_scenes.json").read_text(encoding="utf-8"))
    scene_videos = [Path(rendered_raw[sc["class_name"]]) for sc in spec.get("scenes", [])]

    durations_file = bdir / "audio" / "durations.json"
    word_timings = {}
    if durations_file.exists():
        word_timings = json.loads(durations_file.read_text(encoding="utf-8")).get("word_timings", {})

    sub_files = generate_subtitles_and_chapters(spec, timeline, bdir / "subtitles", word_timings=word_timings)
    burn = not getattr(args, "no_subs", False)
    outputs = compose_final_video(
        spec=spec,
        timeline=timeline,
        scene_videos=scene_videos,
        audio_dir=bdir / "audio",
        ass_path=sub_files["ass"],
        build_root=bdir,
        burn_subtitles=burn,
        encoder=getattr(args, "encoder", "auto"),
        ffmeta_path=sub_files.get("ffmeta"),
    )
    console.print(f"[bold green]成片合成完成！[/bold green]（编码器: `{outputs['encoder']}`，已内嵌 MP4 章节与 +faststart）")
    console.print(f"  发布版成片（双轨硬字幕 + 两遍 -14 LUFS）: {outputs['final']}")
    console.print(f"  纯净母版（无字幕）:                      {outputs['master_clean']}")
    console.print(f"  B 站章节时间轴:                          {sub_files['chapters']}")

    if burn and getattr(args, "qa_final", True):
        final_qa = run_final_subtitled_qa(spec, timeline, outputs["final"], bdir / "frames")
        console.print(f"  硬字幕终审总览图（{final_qa['total_frames']} 帧）:        {final_qa['final_contact_sheet']}")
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


def cmd_boards(args: argparse.Namespace) -> int:
    summary = render_html_boards(
        Path(args.boards_spec),
        project_root=PROJECT_ROOT,
        only_keys=args.only,
    )
    console.print(
        f"[bold green]HTML 混合板书渲染完成：[/bold green]共 {summary['rendered']} 张 1920x1080 底板"
    )
    console.print(f"  底板目录：{summary['output_dir']}")
    console.print(f"  布局索引：{summary['layout_json']}")
    if summary.get("overflows"):
        console.print(f"[yellow]发现 {len(summary['overflows'])} 张板书存在 DOM 溢出，请检查 layout.json！[/yellow]")
    return 0


def cmd_bundle(args: argparse.Namespace) -> int:
    res = bundle_course(
        Path(args.course_spec),
        project_root=PROJECT_ROOT,
        encoder=args.encoder,
        burn_subtitles=not args.no_subs,
    )
    console.print(
        f"[bold green]合集连播打包完成！[/bold green]"
        f"（共 {res['chapter_count']} 章，总长 {res['duration']}s，编码器 `{res['encoder']}`）"
    )
    console.print(f"  合集连播成片：{res['final']}")
    console.print(f"  章节时间轴：  {res['chapters']}")
    if res["missing_audio"]:
        console.print(
            f"[bold yellow]警告：以下场景缺少 synced_voice.m4a，已用静音占位（请先对该集执行 mvp compose）："
            f"{', '.join(res['missing_audio'])}[/bold yellow]"
        )
    return 0


def cmd_build_site(args: argparse.Namespace) -> int:
    pdf_path = Path(args.pdf) if args.pdf else None
    out_html = build_course_site(Path(args.course_spec), project_root=PROJECT_ROOT, pdf_path=pdf_path)
    console.print(f"[bold green]离线交互式课程网页生成完成：[/bold green]{out_html}")
    return 0


def cmd_new_episode(args: argparse.Namespace) -> int:
    ep_id = args.episode_id
    title = args.title or ep_id
    mode = args.mode
    spec_path = PROJECT_ROOT / "specs" / f"{ep_id}.yaml"
    scene_path = PROJECT_ROOT / "scenes" / f"{ep_id}.py"
    if spec_path.exists() or scene_path.exists():
        console.print(f"[red]目标分集已存在：{spec_path} 或 {scene_path}[/red]")
        return 1

    if mode == "hybrid":
        boards_path = PROJECT_ROOT / "specs" / f"{ep_id}_boards.yaml"
        boards_tpl = f"""episode_id: {ep_id}
boards:
  - key: "01_step1"
    topic: "{title}"
    chapter: "核心例题"
    title: "步骤一：建立标准表"
    board_html: |
      <table>
        <thead><tr><th>变量</th><th>x1</th><th>x2</th><th>右端</th></tr></thead>
        <tbody>
          <tr><td>约束 1</td><td class="focus">2</td><td>1</td><td>8</td></tr>
          <tr><td>约束 2</td><td>1</td><td>3</td><td>9</td></tr>
        </tbody>
      </table>
    given: "先观察第一行与第二行的约束系数。"
    eq:
      - "2x₁ + x₂ ≤ 8"
      - "x₁ + 3x₂ ≤ 9"
    hint: "高亮格为主元候选位置。"
"""
        spec_tpl = f"""episode_id: {ep_id}
title: "{title}"
scene_file: "scenes/{ep_id}.py"
boards_dir: "build/{ep_id}/boards"

tts:
  backend: "edge"
  voice: "zh-CN-YunxiNeural"
  rate: "-5%"
  trim_trailing_silence: true
  two_pass_loudness: true

math_checks:
  - id: "sample_check"
    kind: "equality"
    description: "示例核验"
    lhs: "2*3 + 2"
    rhs: "8"

scenes:
  - class_name: "Lesson01"
    chapter_title: "核心例题精讲"
    beats:
      - id: "b01_step1"
        board: "01_step1"
        speech: "先看第一张表，焦点格的系数是二，对应第一条约束。"
        top_note: "混合板书模式：HTML 排版 + Manim 动态聚焦"
"""
        scene_tpl = f'''"""混合板书分集场景：{title}"""

from core.hybrid_board import HybridBoardScene


class Lesson01(HybridBoardScene):
    episode_id = "{ep_id}"
'''
        boards_path.parent.mkdir(parents=True, exist_ok=True)
        boards_path.write_text(boards_tpl, encoding="utf-8")
        console.print(f"  Boards: {boards_path}")
    else:
        spec_tpl = f"""episode_id: {ep_id}
title: "{title}"
scene_file: "scenes/{ep_id}.py"

math_conventions:
  primary_var: "z"

tts:
  backend: "edge"
  voice: "zh-CN-YunxiNeural"
  rate: "-5%"
  trim_trailing_silence: true
  two_pass_loudness: true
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
        speech: "大家好，今天我们用几何直观来理解 {title}，重点盯住右边的核心公式。"
        top_note: "SLATE_2026 极简深炭灰风格 · 无 BGM"
        formulas:
          - "\\\\oint_C f(z)\\\\,\\\\mathrm{{d}}z = 0"
"""
        scene_tpl = f'''"""分集场景脚本：{title}"""

from core.motion import enter, enter_at, pulse_at
from core.synced_scene import SyncedMathScene
from core.theme import apply_theme, make_cn_label, make_formula_card


class IntroScene(SyncedMathScene):
    episode_id = "{ep_id}"

    def construct(self) -> None:
        pal = apply_theme(self, "slate_2026")
        heading = make_cn_label("{title}", font_size=44, color=pal.TEXT_PRIMARY, weight="BOLD").move_to([0, 2.2, 0])
        eq = self.formula_tex("b01_intro", 0, font_size=62, color=pal.TEXT_PRIMARY)
        card, _, _ = make_formula_card(eq, border_color=pal.CARD_BORDER, bg_color="#131518", bg_opacity=0.92)
        card.move_to([0, 0.1, 0])

        self.narrate(
            "b01_intro",
            enter(heading, 0.04, 0.22),
            enter_at(self, "b01_intro", "核心公式", card),
            pulse_at(self, "b01_intro", "核心公式", eq, color=pal.HIGHLIGHT),
            pause=1.0,
        )
'''
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    scene_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(spec_tpl, encoding="utf-8")
    scene_path.write_text(scene_tpl, encoding="utf-8")
    console.print(f"[green]已生成新分集模板（模式: {mode}）：[/green]\n  Spec:  {spec_path}\n  Scene: {scene_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mvp", description="2026 课程工厂版 ManimCE 自动化教学视频流水线 v0.3")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="检测 Python / ManimCE / NVENC / MiKTeX / FFmpeg / Node 环境").set_defaults(
        func=cmd_doctor
    )

    p_new = sub.add_parser("new-episode", help="脚手架创建新分集 Spec 与 Scene")
    p_new.add_argument("episode_id", help="分集唯一 ID，例如 ep05_simplex")
    p_new.add_argument("--title", default="", help="分集标题")
    p_new.add_argument("--mode", default="manim", choices=["manim", "hybrid"], help="场景模式: manim(原生) / hybrid(HTML混合板书)")
    p_new.set_defaults(func=cmd_new_episode)

    p_boards = sub.add_parser("boards", help="调用 Playwright 将 HTML/CSS 混合板书批量渲染为 PNG 与 layout.json")
    p_boards.add_argument("boards_spec", help="板书配置文件路径，例如 specs/ep05_boards.yaml")
    p_boards.add_argument("--only", nargs="*", default=None, help="仅重渲指定 key 的板书")
    p_boards.set_defaults(func=cmd_boards)

    p_bundle = sub.add_parser("bundle", help="按 course.yaml 将精选分集/场景打包为带内嵌章节的合集连播成片")
    p_bundle.add_argument("course_spec", help="课程总览配置文件路径，例如 specs/course.yaml")
    p_bundle.add_argument("--encoder", default="auto", choices=["auto", "cpu", "nvenc"], help="视频编码器")
    p_bundle.add_argument("--no-subs", action="store_true", help="不烧录硬字幕")
    p_bundle.set_defaults(func=cmd_bundle)

    p_site = sub.add_parser("build-site", help="按 course.yaml 一键生成离线单文件交互式课程网页 index.html")
    p_site.add_argument("course_spec", help="课程总览配置文件路径，例如 specs/course.yaml")
    p_site.add_argument("--pdf", default="", help="可选：绑定本地课件 PDF 文件路径以启用页码直链")
    p_site.set_defaults(func=cmd_build_site)

    p_ped = sub.add_parser("audit-pedagogy", help="独立运行 v0.4 教学设计审计（5幕弧/防视觉疲劳/原理覆盖/术语铺垫）")
    p_ped.add_argument("spec", help="分镜 Spec YAML 路径")
    p_ped.add_argument("--strict-pedagogy", action="store_true", help="将教学结构告警作为硬闸门阻断")
    p_ped.set_defaults(func=cmd_audit_pedagogy)

    for name, help_text, fn in [
        ("verify", "运行 SymPy 数学真值验算、LaTeX 审计与 v0.4 教学结构审计", cmd_verify),
        ("tts", "运行并发哈希缓存 TTS、数学口语预处理与词级时间戳采集", cmd_tts),
        ("render", "使用单流连续编码与多进程并行渲染分场景（含整帧对齐与几何 QA）", cmd_render),
        ("qa", "抽取关键帧、聚合几何碰撞与像素安全区硬检并生成审片总览图", cmd_qa),
        ("compose", "零损拼母版、两遍 -14 LUFS 响度、内嵌章节、NVENC 烧双轨字幕与终审抽帧", cmd_compose),
        ("run", "一键执行 Verify → TTS → Render → QA → Compose → Final QA 全链路", cmd_run),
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
            p.add_argument("--force", action="store_true", help="强制忽略内容指纹缓存重新合成全部音频")
            p.add_argument("--strict-tts", action="store_true", help="严禁 Edge-TTS 失败时静默降级为 Windows 离线语音")
            p.add_argument("--concurrency", type=int, default=4, help="TTS 并发请求数（默认 4）")
        if name in ("render", "run"):
            p.add_argument("-q", "--quality", default="l", choices=["l", "m", "h", "k"], help="渲染画质: l/m/h/k")
            p.add_argument("--workers", type=int, default=1, help="多场景并行渲染进程数（默认 1，多 Scene 推荐 2-4）")
            p.add_argument("--legacy-renderer", action="store_true", help="回退到传统 Manim CLI 切片写入器")
        if name in ("render", "compose", "run"):
            p.add_argument("--encoder", default="auto", choices=["auto", "cpu", "nvenc"], help="编码器: auto(自动检测NVENC)/cpu/nvenc")
        if name in ("compose", "run"):
            p.add_argument("--no-subs", action="store_true", help="不烧录硬字幕")
            p.add_argument("--no-qa-final", dest="qa_final", action="store_false", help="跳过烧完字幕后的终审抽帧")
            p.set_defaults(qa_final=True)
        if name in ("verify", "run"):
            p.add_argument("--strict-pedagogy", action="store_true", help="开启教学设计严格闸门（缺阶段/布局疲劳/推导跳跃即阻断）")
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
