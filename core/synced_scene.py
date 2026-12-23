"""音画原生同步基类：整帧对齐时钟 + Spec 自动加载 + 词级卡点 + Mobject 几何碰撞精确质检。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml
from manim import Animation, MathTex, Mobject, MovingCameraScene, VMobject, config


def quantize_to_frame(seconds: float, fps: float) -> float:
    """将任意秒数对齐到最近的 1/fps 整帧边界，消除长视频浮点累计漂移。"""
    if seconds <= 0.0:
        return 0.0
    frames = max(1, int(round(seconds * fps)))
    return frames / fps


def _mobject_label(mob: Mobject) -> str:
    """为几何质检报告生成人类可读的对象名称与文本片段。"""
    cls_name = type(mob).__name__
    for attr in ("tex_string", "original_text", "text"):
        val = getattr(mob, attr, None)
        if isinstance(val, str) and val.strip():
            snippet = val.strip().replace("\n", " ")[:28]
            return f"{cls_name}({snippet})"
    # 如果是卡片 VGroup，尝试从子对象中提取首条文本/公式提示
    for sub in getattr(mob, "submobjects", []):
        for attr in ("tex_string", "original_text", "text"):
            val = getattr(sub, attr, None)
            if isinstance(val, str) and val.strip():
                snippet = val.strip().replace("\n", " ")[:28]
                return f"{cls_name}[{snippet}]"
    return cls_name


class SyncedMathScene(MovingCameraScene):
    """2026 课程工厂版 ManimCE 同步场景基类（100% 向下兼容 v0.1/v0.2）。

    核心能力：
    1. 自动加载 Spec YAML（`self.spec` / `self.beats`）与配音时长 + 词级时间戳（`durations.json`）；
    2. `play_beat(...)` 与 `narrate(...)` 自动按整帧量化驱动动画、等待与呼吸留白，保证总帧数与时间轴零漂移；
    3. `word_window(beat_id, keyword)` 返回关键词在当前动画时段内的归一化窗口，支撑 `enter_at/draw_at/pulse_at`；
    4. 在每个 checkpoint 自动执行 **Mobject 几何包围盒精确碰撞与安全区检测**，写入 `timeline.json`。
    """

    episode_id: str = "ep01_cauchy_demo"

    def setup(self) -> None:
        super().setup()
        self._durations: Dict[str, float] = {}
        self._word_timings: Dict[str, List[Dict[str, Any]]] = {}
        self._spoken_texts: Dict[str, str] = {}
        self._timeline_records: List[Dict[str, Any]] = []
        self.spec: Dict[str, Any] = {}
        self.beats: Dict[str, Dict[str, Any]] = {}
        self._load_spec()
        self._load_durations()

    def _load_spec(self) -> None:
        spec_env = os.environ.get("MVP_SPEC_PATH", "")
        candidates: List[Path] = []
        if spec_env:
            candidates.append(Path(spec_env))
        dur_env = os.environ.get("MVP_DURATIONS_JSON", "")
        if dur_env:
            candidates.append(Path(dur_env).parent.parent / "spec.yaml")
        project_root = Path(__file__).resolve().parents[1]
        candidates.append(project_root / "specs" / f"{self.episode_id}.yaml")

        for path in candidates:
            if path.exists():
                try:
                    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                    self.spec = data
                    self.beats = {
                        b["id"]: b
                        for sc in data.get("scenes", [])
                        for b in sc.get("beats", [])
                        if "id" in b
                    }
                    return
                except Exception:
                    continue

    def _load_durations(self) -> None:
        dur_path = os.environ.get("MVP_DURATIONS_JSON", "")
        if dur_path and Path(dur_path).exists():
            data = json.loads(Path(dur_path).read_text(encoding="utf-8"))
            self._durations = {k: float(v) for k, v in data.get("beats", {}).items()}
            self._word_timings = data.get("word_timings", {})
            for rec in data.get("records", []):
                bid = rec.get("beat_id")
                if bid:
                    self._spoken_texts[bid] = str(rec.get("spoken_text") or rec.get("display_text") or "")

    def get_beat_duration(self, beat_id: str, fallback: float = 4.0) -> float:
        """获取指定 beat 的真实 TTS 时长；独立调试渲染时自动回退到 fallback。"""
        return float(self._durations.get(beat_id, fallback))

    def formula_tex(self, beat_id: str, index: int = 0, *, font_size: int = 48, color: str = "#ECEFF4") -> MathTex:
        """直接按 beat_id 从 Spec 读取公式创建 MathTex，消除重复样板代码。"""
        formulas = self.beats.get(beat_id, {}).get("formulas", [])
        if index >= len(formulas):
            raise IndexError(f"beat `{beat_id}` 缺少第 {index} 条公式（共 {len(formulas)} 条）")
        return MathTex(formulas[index], font_size=font_size, color=color)

    def word_window(
        self,
        beat_id: str,
        keyword: str,
        *,
        span: float = 0.22,
        lead: float = 0.0,
        portion: float = 0.90,
        fallback: Optional[Tuple[float, float]] = None,
    ) -> Tuple[float, float]:
        """将配音里的关键词映射为当前动画 run_time 内的归一化 [start, end] 区间。

        优先级：
        1. `durations.json` 中的精确 `WordBoundary` 词级时间戳；
        2. 按关键词在 `speech` / `spoken_text` 中的字符比例位置估算；
        3. `fallback` 参数或默认 (0.10, 0.32)。
        """
        audio_dur = max(0.2, self.get_beat_duration(beat_id, fallback=4.0))
        anim_dur = max(0.2, audio_dur * max(0.1, portion))
        kw = keyword.strip()

        hit_sec: Optional[float] = None
        timings = self._word_timings.get(beat_id) or []
        if kw and timings:
            # 1) 先尝试在单条 word token 中匹配，再拼接连续 token 滑窗匹配多字中文词
            for item in timings:
                if kw in str(item.get("text", "")):
                    hit_sec = float(item["start"])
                    break
            if hit_sec is None:
                joined = ""
                offsets: List[Tuple[int, int, float]] = []
                for item in timings:
                    t = str(item.get("text", ""))
                    s_idx = len(joined)
                    joined += t
                    offsets.append((s_idx, len(joined), float(item["start"])))
                pos = joined.find(kw)
                if pos >= 0:
                    for s_idx, e_idx, sec in offsets:
                        if s_idx <= pos < e_idx:
                            hit_sec = sec
                            break

        if hit_sec is None and kw:
            raw = str(self.beats.get(beat_id, {}).get("speech") or self._spoken_texts.get(beat_id) or "")
            idx = raw.find(kw)
            if idx >= 0 and len(raw) > 0:
                hit_sec = (idx / len(raw)) * audio_dur

        if hit_sec is None:
            return fallback if fallback is not None else (0.10, min(0.95, 0.10 + span))

        start_ratio = max(0.0, min(0.92, (hit_sec - lead) / anim_dur))
        end_ratio = max(start_ratio + 0.04, min(1.0, start_ratio + span))
        return round(start_ratio, 4), round(end_ratio, 4)

    def _audit_active_geometry(self, beat_id: str) -> Dict[str, Any]:
        """基于当前相机视口，对活跃前景 Mobject 执行精确 2D 包围盒安全区与两两碰撞检测。"""
        frame = self.camera.frame
        fw = float(frame.width)
        fh = float(frame.height)
        cx, cy = float(frame.get_center()[0]), float(frame.get_center()[1])
        x_min, x_max = cx - fw / 2.0, cx + fw / 2.0
        y_min, y_max = cy - fh / 2.0, cy + fh / 2.0

        has_top_note = bool(str(self.beats.get(beat_id, {}).get("top_note", "")).strip())
        # 安全区（与 visual_qa.py 及 ASS 双轨字幕对齐：四边 2.5%，底部主字幕 13%，顶部注释 10%）
        safe_left = x_min + fw * 0.025
        safe_right = x_max - fw * 0.025
        safe_bottom = y_min + fh * 0.13
        safe_top = y_max - fh * (0.10 if has_top_note else 0.025)

        boxes: List[Dict[str, Any]] = []
        edge_violations: List[str] = []
        subtitle_violations: List[str] = []
        top_note_violations: List[str] = []

        for mob in self.mobjects:
            # 跳过纯背景/网格/大遮罩（宽度超过画幅 85% 且处于底层）
            if not isinstance(mob, (Mobject, VMobject)):
                continue
            w = float(getattr(mob, "width", 0.0))
            h = float(getattr(mob, "height", 0.0))
            if w <= 1e-4 or h <= 1e-4:
                continue
            if getattr(mob, "z_index", 0) <= 3 and (w > fw * 0.72 or h > fh * 0.72):
                continue
            # 忽略几乎全透明的已淡出元素
            # Manim 用 None 表示“未显式设置透明度”，按可见处理
            opacities = [getattr(mob, name, None) for name in ("fill_opacity", "stroke_opacity")]
            if all(op is not None and float(op) <= 0.01 for op in opacities):
                if not getattr(mob, "submobjects", []):
                    continue

            left = float(mob.get_left()[0])
            right = float(mob.get_right()[0])
            bottom = float(mob.get_bottom()[1])
            top = float(mob.get_top()[1])
            name = _mobject_label(mob)

            # 只记录真正进入可见画幅内的元素
            if right < x_min or left > x_max or top < y_min or bottom > y_max:
                continue

            if left < safe_left or right > safe_right or top > (y_max - fh * 0.02) or bottom < (y_min + fh * 0.02):
                edge_violations.append(name)
            if bottom < safe_bottom and right > (x_min + fw * 0.10) and left < (x_max - fw * 0.10):
                subtitle_violations.append(f"{name}(y_bot={bottom:.2f}<{safe_bottom:.2f})")
            if has_top_note and top > safe_top and right > (x_min + fw * 0.10) and left < (x_max - fw * 0.10):
                top_note_violations.append(f"{name}(y_top={top:.2f}>{safe_top:.2f})")

            # 仅对前景卡片/文本/公式类对象参与两两重叠检测，避免网格/曲线与点标记误报
            is_foreground_box = getattr(mob, "z_index", 0) >= 10 or any(
                k in type(mob).__name__ for k in ("Tex", "Text", "VGroup")
            )
            if is_foreground_box and w < fw * 0.70 and h < fh * 0.70:
                boxes.append(
                    {
                        "name": name,
                        "left": left,
                        "right": right,
                        "bottom": bottom,
                        "top": top,
                        "area": w * h,
                        "z": int(getattr(mob, "z_index", 0)),
                    }
                )

        overlaps: List[str] = []
        for i in range(len(boxes)):
            a = boxes[i]
            for j in range(i + 1, len(boxes)):
                b = boxes[j]
                # 不同大层级（例如背景图形 z<10 与上层前景卡片 z>=10，或 spotlight 聚焦框 z>=15）不算意外遮挡
                if abs(a["z"] - b["z"]) >= 4:
                    continue
                ox = min(a["right"], b["right"]) - max(a["left"], b["left"])
                oy = min(a["top"], b["top"]) - max(a["bottom"], b["bottom"])
                if ox > 0.06 and oy > 0.06:
                    inter_area = ox * oy
                    min_area = max(1e-6, min(a["area"], b["area"]))
                    ratio = inter_area / min_area
                    # 忽略包含型大背景框（ratio > 0.92 通常是刻意套在对象外的框）
                    if 0.08 <= ratio <= 0.92:
                        overlaps.append(f"{a['name']} <-> {b['name']} ({ratio:.0%})")

        warnings: List[str] = []
        if edge_violations:
            warnings.append(f"边缘安全区越界: {', '.join(edge_violations[:3])}")
        if subtitle_violations:
            warnings.append(f"侵入底部主字幕区: {', '.join(subtitle_violations[:3])}")
        if top_note_violations:
            warnings.append(f"侵入顶部注释区: {', '.join(top_note_violations[:3])}")
        if overlaps:
            warnings.append(f"前景对象包围盒重叠: {', '.join(overlaps[:3])}")

        return {
            "status": "PASS" if not warnings else "WARN",
            "checked_objects": len(boxes),
            "edge_violations": edge_violations,
            "subtitle_violations": subtitle_violations,
            "top_note_violations": top_note_violations,
            "overlaps": overlaps,
            "warnings": warnings,
        }

    def play_beat(
        self,
        beat_id: str,
        *animations: Animation,
        fallback_duration: float = 4.0,
        anim_run_time: Optional[float] = None,
        breath_time: float = 0.9,
        note: str = "",
        capture_checkpoint: bool = True,
        check_geometry: bool = True,
        pause_point: Optional[bool] = None,
        challenge_question: str = "",
        **play_kwargs: Any,
    ) -> None:
        """播放一个与配音节拍整帧对齐的动画单元，并记录抽帧时刻、教学阶段与几何碰撞 QA。"""
        fps = float(config.frame_rate or 30)
        start_t = float(self.renderer.time)
        target_speech = self.get_beat_duration(beat_id, fallback=fallback_duration)
        beat_meta = self.beats.get(beat_id, {})

        if animations:
            raw_rt = anim_run_time if anim_run_time is not None else min(max(target_speech * 0.55, 0.8), 3.2)
            rt = quantize_to_frame(raw_rt, fps)
            self.play(*animations, run_time=rt, **play_kwargs)
            elapsed = rt
        else:
            elapsed = 0.0

        # 动画刚落定、尚未清空画面前的黄金抽帧与几何质检时刻
        checkpoint_t = float(self.renderer.time) + (1.0 / fps)
        geo_qa = self._audit_active_geometry(beat_id) if check_geometry else None

        remaining_speech = max(0.0, target_speech - elapsed)
        breath_scale = float(os.environ.get("MVP_BREATH_SCALE", "1.0"))
        effective_breath = max(0.0, breath_time * breath_scale)
        raw_wait = remaining_speech + effective_breath
        if raw_wait > (0.5 / fps):
            self.wait(quantize_to_frame(raw_wait, fps))

        end_t = float(self.renderer.time)
        stage = str(beat_meta.get("stage", "")).strip().lower()
        layout = str(beat_meta.get("layout", "")).strip().lower()
        is_pause = (
            bool(pause_point)
            if pause_point is not None
            else (stage == "checkpoint" or layout == "pause_challenge" or bool(beat_meta.get("pause_seconds")))
        )
        question_text = challenge_question or str(beat_meta.get("question", "")).strip()

        rec: Dict[str, Any] = {
            "beat_id": beat_id,
            "scene": self.__class__.__name__,
            "start": round(start_t, 4),
            "checkpoint": round(min(checkpoint_t, max(start_t, end_t - 1.0 / fps)), 4)
            if capture_checkpoint
            else None,
            "end": round(end_t, 4),
            "audio_duration": round(target_speech, 3),
            "breath_time": round(effective_breath, 3),
            "note": note,
        }
        if stage:
            rec["stage"] = stage
        if layout:
            rec["layout"] = layout
        if is_pause:
            rec["pause_point"] = True
            rec["pause_at"] = round(max(start_t, end_t - 0.12), 4)
            if question_text:
                rec["challenge_question"] = question_text
        if geo_qa is not None:
            rec["geometry_qa"] = geo_qa
        self._timeline_records.append(rec)

    def narrate(
        self,
        beat_id: str,
        *animations: Animation,
        portion: float = 0.90,
        pause: float = 0.20,
        **kwargs: Any,
    ) -> None:
        """高频快捷写法：让句内组合动画覆盖配音时长的 portion 比例，并在句尾留短呼吸停顿。"""
        dur = self.get_beat_duration(beat_id)
        speech_note = str(self.beats.get(beat_id, {}).get("speech", ""))[:40]
        self.play_beat(
            beat_id,
            *animations,
            anim_run_time=dur * portion,
            breath_time=pause,
            note=kwargs.pop("note", speech_note),
            **kwargs,
        )

    def tear_down(self) -> None:
        super().tear_down()
        out_path = os.environ.get("MVP_TIMELINE_JSON", "")
        if not out_path:
            return
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        existing: Dict[str, Any] = {}
        if p.exists():
            try:
                existing = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                existing = {}
        scenes_map = existing.get("scenes", {})
        scenes_map[self.__class__.__name__] = {
            "total_duration": round(float(self.renderer.time), 4),
            "fps": int(round(float(config.frame_rate or 30))),
            "beats": self._timeline_records,
        }
        existing["episode_id"] = self.episode_id
        existing["scenes"] = scenes_map
        p.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
