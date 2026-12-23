"""教学设计结构审计器（v0.4 Pedagogy Auditor）。

除数学真值外，从 5 个维度对分镜 Spec 执行确定性教学质量审计：
1. 5 幕教学弧完整性（hook -> identify -> walkthrough -> checkpoint -> transfer）；
2. 视觉布局防疲劳（检测连续过多步使用单一布局）；
3. 一算一理（Invariant）检查（拦截连续纯算术播报、缺少“为什么”的推导跳跃）；
4. 核心术语首现铺垫检查（防止零基础开篇直接砸生词）；
5. 母题迁移与自测脚手架检查（三层渐进提示 hints 与决策卡 cheat_sheet）。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Set

PEDAGOGY_STAGES = ("hook", "identify", "walkthrough", "checkpoint", "transfer")

STAGE_LABELS = {
    "hook": "直觉铺垫",
    "identify": "题型识别",
    "walkthrough": "原理演算",
    "checkpoint": "思考暂停",
    "transfer": "迁移快练",
}

SUPPORTED_LAYOUTS = (
    "split_board",
    "hero_intuition",
    "decision_tree",
    "focus_zoom",
    "pause_challenge",
    "transfer_matrix",
)

# 口播中表征“讲清楚为什么/底层因果”的高频信号词
_REASONING_MARKERS = (
    "因为",
    "所以",
    "之所以",
    "原因",
    "本质",
    "保证",
    "守恒",
    "等价",
    "否则",
    "如果",
    "只要",
    "为什么",
    "换句话说",
    "意味着",
    "决定",
    "不改变",
)


def _has_reasoning_signal(beat: Dict[str, Any]) -> bool:
    if str(beat.get("why", "")).strip():
        return True
    if str(beat.get("misconception", "")).strip():
        return True
    text = f"{beat.get('speech', '')} {beat.get('top_note', '')}"
    return any(tok in text for tok in _REASONING_MARKERS)


def audit_pedagogy(spec: Dict[str, Any], report_dir: Path | None = None) -> Dict[str, Any]:
    """对单集 Spec 执行教学设计结构审计，返回结构化报告并可选写入 JSON/MD。"""
    ped_cfg = spec.get("pedagogy") or {}
    strict = bool(ped_cfg.get("strict", False))
    max_same_layout = int(ped_cfg.get("max_consecutive_same_layout", 5))
    max_dry_calc = int(ped_cfg.get("max_consecutive_dry_walkthrough", 3))
    key_terms: List[str] = [str(t).strip() for t in ped_cfg.get("key_terms", []) if str(t).strip()]
    required_stages: List[str] = list(ped_cfg.get("required_stages", PEDAGOGY_STAGES))

    all_beats: List[Dict[str, Any]] = []
    scenes = spec.get("scenes", [])
    for sc in scenes:
        for b in sc.get("beats", []):
            item = dict(b)
            item["_scene"] = sc.get("class_name", "")
            all_beats.append(item)

    explicit_stage_count = sum(1 for b in all_beats if b.get("stage"))
    has_pedagogy_schema = bool(ped_cfg) or explicit_stage_count > 0

    stage_counts: Dict[str, int] = {s: 0 for s in PEDAGOGY_STAGES}
    layout_counts: Dict[str, int] = {}
    issues: List[Dict[str, Any]] = []

    def _add_issue(severity: str, category: str, location: str, message: str) -> None:
        issues.append(
            {
                "severity": severity,
                "category": category,
                "location": location,
                "message": message,
            }
        )

    # 1. 统计阶段分布与合法性
    seen_stages: Set[str] = set()
    for b in all_beats:
        st = str(b.get("stage", "")).strip().lower()
        if st:
            if st not in PEDAGOGY_STAGES:
                _add_issue(
                    "warn",
                    "stage",
                    b.get("id", "?"),
                    f"未识别的教学阶段 `{st}`，建议使用标准 5 幕枚举：{', '.join(PEDAGOGY_STAGES)}",
                )
            else:
                stage_counts[st] += 1
                seen_stages.add(st)

        layout = str(b.get("layout") or ("pause_challenge" if st == "checkpoint" else "split_board")).strip()
        layout_counts[layout] = layout_counts.get(layout, 0) + 1
        if layout not in SUPPORTED_LAYOUTS:
            _add_issue(
                "warn",
                "layout",
                b.get("id", "?"),
                f"自定义布局 `{layout}` 不在内置 6 种布局列表中，请确认样式表已定义",
            )

    missing_stages = [s for s in required_stages if stage_counts.get(s, 0) == 0]
    if has_pedagogy_schema and missing_stages:
        sev = "error" if strict else "warn"
        labels = "、".join(f"{s}({STAGE_LABELS.get(s, s)})" for s in missing_stages)
        _add_issue(
            sev,
            "arc",
            spec.get("episode_id", "episode"),
            f"5 幕教学弧不完整，缺少阶段：{labels}",
        )
    elif not has_pedagogy_schema and len(all_beats) >= 6:
        _add_issue(
            "info",
            "arc",
            spec.get("episode_id", "episode"),
            "未声明 `stage` / `pedagogy` 教学元数据，建议按 5 幕教学弧补充直觉铺垫、思考暂停与迁移快练",
        )

    # 2. 视觉布局连续重复（防视觉疲劳）检查
    run_layout = ""
    run_start_id = ""
    run_len = 0
    for idx, b in enumerate(all_beats):
        st = str(b.get("stage", "")).strip().lower()
        cur_layout = str(b.get("layout") or ("pause_challenge" if st == "checkpoint" else "split_board")).strip()
        if cur_layout == run_layout:
            run_len += 1
        else:
            if run_len > max_same_layout:
                _add_issue(
                    "warn",
                    "layout_fatigue",
                    f"{run_start_id}..{all_beats[idx - 1].get('id', '?')}",
                    f"连续 {run_len} 步均使用 `{run_layout}` 布局（阈值 {max_same_layout}），建议穿插 `focus_zoom` / `pause_challenge` / `decision_tree` 打破视觉疲劳",
                )
            run_layout = cur_layout
            run_start_id = b.get("id", "?")
            run_len = 1
    if run_len > max_same_layout and all_beats:
        _add_issue(
            "warn",
            "layout_fatigue",
            f"{run_start_id}..{all_beats[-1].get('id', '?')}",
            f"连续 {run_len} 步均使用 `{run_layout}` 布局（阈值 {max_same_layout}），建议切换布局节奏",
        )

    # 3. 推导跳跃 / 纯算术播报检查（一算一理 Invariant Audit）
    dry_streak = 0
    dry_start_id = ""
    why_covered = 0
    walkthrough_total = 0
    for idx, b in enumerate(all_beats):
        st = str(b.get("stage", "")).strip().lower()
        is_walk = (st == "walkthrough") or (not st and bool(b.get("formulas")))
        if not is_walk:
            if dry_streak > max_dry_calc:
                _add_issue(
                    "warn",
                    "reasoning_gap",
                    f"{dry_start_id}..{all_beats[idx - 1].get('id', '?')}",
                    f"连续 {dry_streak} 个演算步骤缺少原理/因果解释（既无 `why` 字段也无因果词），易让零基础觉得“只教怎么算没讲为什么”",
                )
            dry_streak = 0
            continue

        walkthrough_total += 1
        if _has_reasoning_signal(b):
            why_covered += 1
            if dry_streak > max_dry_calc:
                _add_issue(
                    "warn",
                    "reasoning_gap",
                    f"{dry_start_id}..{all_beats[idx - 1].get('id', '?')}",
                    f"连续 {dry_streak} 个演算步骤缺少原理/因果解释（建议补充 `why` 不变式说明）",
                )
            dry_streak = 0
        else:
            if dry_streak == 0:
                dry_start_id = b.get("id", "?")
            dry_streak += 1
    if dry_streak > max_dry_calc and all_beats:
        _add_issue(
            "warn",
            "reasoning_gap",
            f"{dry_start_id}..{all_beats[-1].get('id', '?')}",
            f"末尾连续 {dry_streak} 个演算步骤缺少原理/因果解释（建议补充 `why` 不变式说明）",
        )

    # 4. 关键术语首次出现铺垫检查
    for term in key_terms:
        first_idx = None
        for idx, b in enumerate(all_beats):
            if term in str(b.get("speech", "")) or term in str(b.get("subtitle", "")):
                first_idx = idx
                break
        if first_idx is None:
            continue
        first_beat = all_beats[first_idx]
        first_stage = str(first_beat.get("stage", "")).strip().lower()
        context_text = str(first_beat.get("speech", "")) + " " + str(first_beat.get("why", ""))
        if first_idx > 0:
            context_text = str(all_beats[first_idx - 1].get("speech", "")) + " " + context_text
        explained = (
            first_stage in ("hook", "identify")
            or bool(re.search(r"叫做|称为|意思是|就是|所谓|本质|也就是", context_text))
            or bool(first_beat.get("why"))
        )
        if not explained:
            _add_issue(
                "warn",
                "term_intro",
                first_beat.get("id", "?"),
                f"核心术语 `{term}` 首次出现于 `{first_stage or '未标注阶段'}` 且上下文未见直觉解释，零基础可能卡壳",
            )

    # 5. 思考暂停与三层迁移自测脚手架检查
    checkpoint_beats = [
        b for b in all_beats if str(b.get("stage", "")).lower() == "checkpoint" or b.get("pause_seconds")
    ]
    for cb in checkpoint_beats:
        if not str(cb.get("question") or cb.get("speech", "")).strip():
            _add_issue("warn", "checkpoint", cb.get("id", "?"), "思考暂停节拍建议补充明确的 `question` 提问句")

    scenes_with_hints = sum(1 for sc in scenes if sc.get("hints"))
    has_cheat_sheet = bool(spec.get("cheat_sheet") or ped_cfg.get("cheat_sheet"))
    if has_pedagogy_schema and not has_cheat_sheet:
        _add_issue(
            "info",
            "transfer",
            spec.get("episode_id", "episode"),
            "尚未配置 `cheat_sheet`（3 秒选法决策卡），补充后可在交互网页站一键展示考前速查抽屉",
        )

    # 教学设计健康分（0-100，便于跨版本量化对比教学升级幅度）
    score = 100
    score -= len(missing_stages) * 12 if has_pedagogy_schema else 20
    score -= sum(8 for i in issues if i["category"] == "layout_fatigue")
    score -= sum(8 for i in issues if i["category"] == "reasoning_gap")
    score -= sum(6 for i in issues if i["category"] == "term_intro")
    if has_pedagogy_schema and not has_cheat_sheet:
        score -= 5
    score = max(0, min(100, score))

    errors = [i for i in issues if i["severity"] == "error"]
    report = {
        "episode_id": spec.get("episode_id", "unknown"),
        "strict": strict,
        "passed": len(errors) == 0,
        "score": score,
        "total_beats": len(all_beats),
        "stage_counts": stage_counts,
        "missing_stages": missing_stages if has_pedagogy_schema else [],
        "layout_counts": layout_counts,
        "reasoning_coverage": round(why_covered / walkthrough_total, 3) if walkthrough_total else 1.0,
        "checkpoint_count": len(checkpoint_beats),
        "scenes_with_3tier_hints": scenes_with_hints,
        "has_cheat_sheet": has_cheat_sheet,
        "issues": issues,
    }

    if report_dir is not None:
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "pedagogy_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        md_lines = [
            f"# 教学设计结构审计报告（{report['episode_id']}）",
            "",
            f"- **教学设计健康分**：`{score} / 100`（严格模式：`{'开启' if strict else '关闭'}`）",
            f"- **节拍总数**：{len(all_beats)} | **思考暂停点**：{len(checkpoint_beats)} | **原理覆盖率**：{report['reasoning_coverage']:.0%}",
            f"- **5 幕教学弧分布**：" + " / ".join(f"{STAGE_LABELS[k]} `{v}`" for k, v in stage_counts.items()),
            f"- **视觉布局分布**：" + " / ".join(f"`{k}`: {v}" for k, v in layout_counts.items()),
            "",
            "| 级别 | 维度 | 位置 | 诊断与改进建议 |",
            "| :--- | :--- | :--- | :--- |",
        ]
        if issues:
            for iss in issues:
                md_lines.append(
                    f"| **{iss['severity'].upper()}** | `{iss['category']}` | `{iss['location']}` | {iss['message']} |"
                )
        else:
            md_lines.append("| **PASS** | `all` | `-` | 5 幕教学弧完整，布局节奏丰富，原理与迁移结构健康 |")
        (report_dir / "pedagogy_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    return report
