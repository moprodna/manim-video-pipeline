"""单流连续视频编码器（PyAV）：免去海量 partial_movie_files I/O，静帧零重复转色，支持 NVENC 硬编。"""

from __future__ import annotations

import os
import subprocess
from functools import lru_cache
from typing import Dict

import av
from manim import config
from manim.scene.scene_file_writer import SceneFileWriter


@lru_cache(maxsize=4)
def probe_nvenc_ffmpeg(ffmpeg_exe: str) -> bool:
    """实测当前机器是否能真实初始化 FFmpeg h264_nvenc 编码器。"""
    try:
        proc = subprocess.run(
            [
                ffmpeg_exe,
                "-hide_banner",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=320x180:d=0.1",
                "-c:v",
                "h264_nvenc",
                "-f",
                "null",
                "-",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=8,
        )
        return proc.returncode == 0
    except Exception:
        return False


@lru_cache(maxsize=1)
def probe_nvenc_pyav() -> bool:
    """实测当前环境 PyAV 是否支持直接打开 h264_nvenc 编码器。"""
    try:
        container = av.open(os.devnull, mode="w", format="mp4")
        try:
            stream = container.add_stream("h264_nvenc", rate=30)
            stream.width = 320
            stream.height = 180
            stream.pix_fmt = "yuv420p"
            frame = av.VideoFrame(320, 180, "yuv420p")
            stream.encode(frame)
            return True
        finally:
            container.close()
    except Exception:
        return False


def resolve_encoder(requested: str, ffmpeg_exe: str | None = None, *, for_pyav: bool = False) -> str:
    """解析编码器选择（auto / cpu / nvenc），不可用时安全回退到 cpu。"""
    req = (requested or "auto").lower()
    if req == "cpu":
        return "cpu"
    if req in ("auto", "nvenc"):
        ok = probe_nvenc_pyav() if for_pyav else (probe_nvenc_ffmpeg(ffmpeg_exe) if ffmpeg_exe else False)
        if ok:
            return "nvenc"
    return "cpu"


class SingleStreamWriter(SceneFileWriter):
    """整个 Scene 仅维护一个 PyAV 连续输出流。

    相比 Manim 默认 writer：
    1. 跳过每个 play/wait 产生临时切片与二次 FFmpeg concat 的磁盘开销；
    2. wait() 静止画面只做一次 RGBA -> YUV420P 转换，按 repeat 次数复写 PTS；
    3. 先写入 `.part.mp4`，完整 flush 后原子替换正式输出文件。
    """

    def __init__(self, *args, **kwargs) -> None:
        self._encoder_pref = os.environ.get("MVP_ENCODER", "cpu")
        self._crf = os.environ.get("MVP_WRITER_CRF", "14")
        self._preset = os.environ.get("MVP_WRITER_PRESET", "veryfast")
        super().__init__(*args, **kwargs)

    def _open_stream(self) -> None:
        if hasattr(self, "_av_output"):
            return
        self.movie_file_path.parent.mkdir(parents=True, exist_ok=True)
        self._part_path = self.movie_file_path.with_suffix(".part.mp4")
        fps = int(round(float(config.frame_rate)))
        width = int(config.pixel_width)
        height = int(config.pixel_height)

        encoder = resolve_encoder(self._encoder_pref, for_pyav=True)
        codec_name = "h264_nvenc" if encoder == "nvenc" else "libx264"
        options: Dict[str, str]
        if codec_name == "h264_nvenc":
            options = {"preset": "p3", "rc": "constqp", "qp": "16", "g": str(max(fps * 2, 30))}
        else:
            options = {
                "crf": self._crf,
                "preset": self._preset,
                "threads": str(min(6, os.cpu_count() or 4)),
                "g": str(max(fps * 2, 30)),
            }

        self._av_output = av.open(str(self._part_path), mode="w")
        self._av_stream = self._av_output.add_stream(codec_name, rate=fps, options=options)
        self._av_stream.width = width
        self._av_stream.height = height
        self._av_stream.pix_fmt = "yuv420p"
        self._frame_index = 0

    def begin_animation(self, allow_write: bool = False, **kwargs) -> None:
        if allow_write:
            self._open_stream()

    def write_frame(self, frame_or_renderer, num_frames: int = 1, *, repeat: int | None = None) -> None:
        # 兼容 Manim 不同版本的签名（write_frame(pixels, num_frames=k) / write_frame(pixels, repeat=k)）
        self._open_stream()
        pixels = frame_or_renderer if not hasattr(frame_or_renderer, "get_frame") else frame_or_renderer.get_frame()
        count = repeat if repeat is not None else int(num_frames)
        frame = av.VideoFrame.from_ndarray(pixels, format="rgba").reformat(format="yuv420p")
        for _ in range(max(1, count)):
            frame.pts = self._frame_index
            self._frame_index += 1
            for packet in self._av_stream.encode(frame):
                self._av_output.mux(packet)

    def end_animation(self, allow_write: bool = False) -> None:
        # 不在单个 play/wait 边界关闭编码器，保持全 Scene 连续编码
        return

    def finish(self) -> None:
        if hasattr(self, "_av_output"):
            for packet in self._av_stream.encode():
                self._av_output.mux(packet)
            self._av_output.close()
            del self._av_output
            self._part_path.replace(self.movie_file_path)

    def combine_to_movie(self) -> None:
        # 已在 finish() 中直接产出完整连续 mp4，无需合并 partial_movie_files
        return

    def clean_cache(self) -> None:
        return
