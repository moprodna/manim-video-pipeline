"""音画原生同步基类：由音频真实时长反向驱动动画 run_time、呼吸留白与质检抽帧时间轴。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from manim import Animation, MovingCameraScene


class SyncedMathScene(MovingCameraScene):
    """2026 改良版 ManimCE 同步场景基类。

    核心能力：
    1. 自动从环境变量 `MVP_DURATIONS_JSON` 读取各分镜 beat 的真实配音时长；
    2. 每次调用 `play_beat(...)` 时，自动协调动画时长、等待时间与消化呼吸留白（breath_time）；
    3. 自动在 `MVP_TIMELINE_JSON` 落盘每个镜头的精确起止时间与关键质检抽帧点（checkpoint），
       供后续 Visual QA 精准抽帧和 FFmpeg 字幕/章节合成使用。
    """

    episode_id: str = "ep01_cauchy_demo"

    def setup(self) -> None:
        super().setup()
        self._durations: Dict[str, float] = {}
        self._timeline_records: List[Dict[str, Any]] = []
        self._load_durations()

    def _load_durations(self) -> None:
        dur_path = os.environ.get("MVP_DURATIONS_JSON", "")
        if dur_path and Path(dur_path).exists():
            data = json.loads(Path(dur_path).read_text(encoding="utf-8"))
            self._durations = {k: float(v) for k, v in data.get("beats", {}).items()}

    def get_beat_duration(self, beat_id: str, fallback: float = 4.0) -> float:
        """获取指定 beat 的真实 TTS 时长；独立调试渲染时自动回退到 fallback。"""
        return float(self._durations.get(beat_id, fallback))

    def play_beat(
        self,
        beat_id: str,
        *animations: Animation,
        fallback_duration: float = 4.0,
        anim_run_time: Optional[float] = None,
        breath_time: float = 0.9,
        note: str = "",
        capture_checkpoint: bool = True,
        **play_kwargs: Any,
    ) -> None:
        """播放一个与配音节拍严格对齐的动画单元。

        策略：
        - target_speech = 真实配音时长（无音频时用 fallback_duration）
        - 若动画时长短于配音，在动画完成后自动 self.wait 补足剩余朗读时间；
        - 额外追加 breath_time（呼吸留白，防止观众跟不上节奏）；
        - 在动画落定且处于视觉最清晰的瞬间记录 checkpoint 抽帧时间戳。
        """
        start_t = float(self.renderer.time)
        target_speech = self.get_beat_duration(beat_id, fallback=fallback_duration)

        if animations:
            rt = anim_run_time if anim_run_time is not None else min(max(target_speech * 0.55, 0.8), 3.2)
            self.play(*animations, run_time=rt, **play_kwargs)
            elapsed = rt
        else:
            elapsed = 0.0

        # 动画刚落定、尚未清空画面前的黄金抽帧时刻
        checkpoint_t = float(self.renderer.time) + 0.15

        remaining_speech = max(0.0, target_speech - elapsed)
        breath_scale = float(os.environ.get("MVP_BREATH_SCALE", "1.0"))
        effective_breath = max(0.0, breath_time * breath_scale)
        total_wait = remaining_speech + effective_breath
        if total_wait > 0.05:
            self.wait(total_wait)

        end_t = float(self.renderer.time)
        self._timeline_records.append(
            {
                "beat_id": beat_id,
                "scene": self.__class__.__name__,
                "start": round(start_t, 3),
                "checkpoint": round(min(checkpoint_t, end_t - 0.05), 3) if capture_checkpoint else None,
                "end": round(end_t, 3),
                "audio_duration": round(target_speech, 3),
                "breath_time": round(effective_breath, 3),
                "note": note,
            }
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
            "total_duration": round(float(self.renderer.time), 3),
            "beats": self._timeline_records,
        }
        existing["episode_id"] = self.episode_id
        existing["scenes"] = scenes_map
        p.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
