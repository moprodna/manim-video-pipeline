"""Manim Video Pipeline v0.3 核心回归测试套件。"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from manim import Rectangle, Square

from core.pedagogy_ui import (
    make_countdown_bar,
    make_decision_flow,
    make_invariant_banner,
    make_misconception_card,
)
from core.synced_scene import SyncedMathScene, quantize_to_frame
from pipeline import tts_engine
from pipeline.course_factory import build_course_site, bundle_course
from pipeline.env_bootstrap import ensure_ffmpeg
from pipeline.math_verifier import audit_latex_formulas, run_symbolic_check, verify_spec
from pipeline.pedagogy_auditor import audit_pedagogy
from pipeline.tts_engine import (
    _beat_fingerprint,
    _wrap_cn_subtitle,
    auto_split_captions,
    generate_episode_tts,
    generate_subtitles_and_chapters,
    preprocess_for_tts,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_quantize_to_frame_exact():
    assert quantize_to_frame(0.0, 60.0) == 0.0
    assert quantize_to_frame(1.0, 60.0) == pytest.approx(1.0)
    # 1/60s 的整倍数检查
    q = quantize_to_frame(2.341, 60.0)
    assert round(q * 60.0) == pytest.approx(q * 60.0)
    assert abs(q - 2.341) <= (0.5 / 60.0) + 1e-9


def test_math_verifier_symbolic_and_min_max():
    r1 = run_symbolic_check({"id": "c1", "kind": "equality", "lhs": "Min(5, 1) + Max(2, 7)", "rhs": "8"})
    assert r1["passed"] is True

    r2 = run_symbolic_check(
        {"id": "c2", "kind": "cauchy_riemann", "u": "x**2 - y**2", "v": "2*x*y"}
    )
    assert r2["passed"] is True

    r3 = run_symbolic_check(
        {"id": "c3", "kind": "contour_power_integral", "n": -1, "expected": "2*pi*I"}
    )
    assert r3["passed"] is True

    r4 = run_symbolic_check(
        {"id": "c4", "kind": "residue", "expr": "z**3 / (z - 1)**3", "pole": "1", "expected": "3"}
    )
    assert r4["passed"] is True


def test_latex_audit_catches_derivative_and_pole_typos():
    bad_spec = {
        "math_conventions": {"primary_var": "z"},
        "scenes": [
            {
                "class_name": "S1",
                "beats": [
                    {
                        "id": "b1",
                        "formulas": [r"\frac{d}{dx} F(z) = f(z)", r"\oint_{l} f(z)dz"],
                        "pole_var_checks": [{"must_contain": "f_2'(b)"}],
                    }
                ],
            }
        ],
    }
    issues = audit_latex_formulas(bad_spec)
    errors = [i for i in issues if i["severity"] == "error"]
    assert len(errors) == 2
    assert any("自变量笔误" in e["message"] for e in errors)
    assert any("极点代入一致性" in e["message"] for e in errors)


def test_existing_specs_pass_verify(tmp_path: Path):
    for name in ("ep01_cauchy_demo.yaml", "ep03_cauchy_refined.yaml", "ep04_least_cost.yaml"):
        spec_path = PROJECT_ROOT / "specs" / name
        if not spec_path.exists():
            continue
        spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
        report = verify_spec(spec, tmp_path / f"{name}.json")
        assert report["passed"] is True, f"{name} 验算失败: {report}"


def test_tts_preprocess_and_fingerprint_change():
    spoken = preprocess_for_tts("沿围道积分等于 2πi，变量 x₁ 与 z³ 满足 f'(a) ≠ 0")
    assert "二派艾" in spoken
    assert "一" in spoken
    assert "z 的三次方" in spoken
    assert "不等于" in spoken

    fp1 = _beat_fingerprint("edge", "你好世界", "zh-CN-YunxiNeural", "-5%", True)
    fp2 = _beat_fingerprint("edge", "你好世界！", "zh-CN-YunxiNeural", "-5%", True)
    fp3 = _beat_fingerprint("edge", "你好世界", "zh-CN-YunxiNeural", "+8%", True)
    assert fp1 != fp2
    assert fp1 != fp3


def _tts_spec(text: str = "你好", **tts) -> dict:
    return {
        "episode_id": "tts_ep",
        "tts": tts,
        "scenes": [{"class_name": "S", "beats": [{"id": "b1", "speech": text}]}],
    }


@pytest.fixture
def fake_tts(monkeypatch):
    """用可控的假引擎替换网络与音频探测；state["online"] 控制 Edge 是否可用。"""
    state = {"online": True, "edge_calls": []}

    async def edge(text, out_mp3, voice, rate, **_):
        state["edge_calls"].append(text)
        if not state["online"] or text == "坏节拍":
            raise RuntimeError("offline")
        out_mp3.write_bytes(b"E" * 1000)
        return []

    monkeypatch.setattr(tts_engine, "_synth_edge_tts", edge)
    monkeypatch.setattr(
        tts_engine, "_synth_windows_sapi_fallback", lambda text, out, ff, rate=0: out.write_bytes(b"S" * 1000)
    )
    monkeypatch.setattr(tts_engine, "probe_audio_duration", lambda *a, **k: 1.0)
    return state


def test_strict_tts_rejects_cached_fallback(tmp_path: Path, fake_tts):
    fake_tts["online"] = False
    first = generate_episode_tts(_tts_spec(), tmp_path, max_retries=1)
    again = generate_episode_tts(_tts_spec(), tmp_path, max_retries=1)
    assert first["fallback_beats"] == again["fallback_beats"] == ["b1"]
    assert again["cache_hits"] == 1

    with pytest.raises(RuntimeError, match="strict-tts"):
        generate_episode_tts(_tts_spec(), tmp_path, max_retries=1, strict=True)

    fake_tts["online"] = True
    fixed = generate_episode_tts(_tts_spec(), tmp_path, max_retries=1, strict=True)
    assert fixed["engine"] == "edge-tts" and fixed["fallback_beats"] == []


def test_tts_does_not_trust_unrecorded_mp3(tmp_path: Path, fake_tts):
    (tmp_path / "b1.mp3").write_bytes(b"O" * 1000)
    trusted = generate_episode_tts(_tts_spec(), tmp_path, trust_existing=True)
    assert trusted["cache_hits"] == 1 and fake_tts["edge_calls"] == []

    (tmp_path / "manifest.json").unlink()
    fresh = generate_episode_tts(_tts_spec("新台词"), tmp_path)
    assert fresh["cache_hits"] == 0 and fake_tts["edge_calls"] == ["新台词"]


def test_failed_tts_run_keeps_only_valid_cache(tmp_path: Path, fake_tts):
    generate_episode_tts(_tts_spec("旧台词"), tmp_path)
    broken = _tts_spec("新台词")
    broken["scenes"][0]["beats"].append({"id": "b2", "speech": "坏节拍"})
    with pytest.raises(RuntimeError):
        generate_episode_tts(broken, tmp_path, max_retries=1, strict=True, concurrency=1)

    # b1 已换成新台词：改回旧台词必须重合成，不能命中失败前的旧指纹
    assert generate_episode_tts(_tts_spec("新台词"), tmp_path)["cache_hits"] == 1
    assert generate_episode_tts(_tts_spec("旧台词"), tmp_path)["cache_hits"] == 0


def test_local_recording_change_invalidates_cache(tmp_path: Path, fake_tts):
    rec = tmp_path / "rec"
    rec.mkdir()
    spec = _tts_spec(backend="local_dir", local_dir=str(rec))
    (rec / "b1.mp3").write_bytes(b"1" * 1000)
    generate_episode_tts(spec, tmp_path / "audio")
    assert generate_episode_tts(spec, tmp_path / "audio")["cache_hits"] == 1
    (rec / "b1.mp3").write_bytes(b"2" * 1000)
    assert generate_episode_tts(spec, tmp_path / "audio")["cache_hits"] == 0
    assert (tmp_path / "audio" / "b1.mp3").read_bytes() == b"2" * 1000


def test_bundle_keeps_subtitles_and_audio_aligned(tmp_path: Path):
    """两集 beat_id 相同且第一集缺音频：字幕不得串集，第二集声音仍从 2 秒开始。"""
    ff = ensure_ffmpeg()

    def run(*args: str) -> str:
        proc = subprocess.run([ff, "-hide_banner", "-y", *args], capture_output=True, text=True, errors="ignore")
        assert proc.returncode == 0, proc.stderr
        return proc.stderr

    episodes = []
    for i, text in enumerate(("第一集台词", "第二集台词"), 1):
        bdir = tmp_path / f"ep{i}"
        for sub in ("frames", "video"):
            (bdir / sub).mkdir(parents=True)
        video = bdir / "video" / "scene.mp4"
        run("-f", "lavfi", "-i", "color=red:s=320x180:r=15:d=2", "-pix_fmt", "yuv420p", str(video))
        if i == 2:
            run("-f", "lavfi", "-i", "sine=440:d=2:r=48000", "-c:a", "aac", str(bdir / "video" / "synced_voice.m4a"))
        spec = {
            "episode_id": f"ep{i}",
            "scenes": [{"class_name": "IntroScene", "beats": [{"id": "b01_intro", "speech": text}]}],
        }
        timeline = {
            "scenes": {
                "IntroScene": {
                    "total_duration": 2.0,
                    "beats": [{"beat_id": "b01_intro", "start": 0, "end": 2, "audio_duration": 1.5}],
                }
            }
        }
        (bdir / "spec.yaml").write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
        (bdir / "frames" / "timeline.json").write_text(json.dumps(timeline), encoding="utf-8")
        (bdir / "video" / "rendered_scenes.json").write_text(json.dumps({"IntroScene": str(video)}), encoding="utf-8")
        episodes.append({"spec": str(bdir / "spec.yaml"), "build_dir": str(bdir)})

    course = tmp_path / "course.yaml"
    course.write_text(
        yaml.safe_dump({"course_id": "c", "bundle_dir": str(tmp_path / "out"), "episodes": episodes}), encoding="utf-8"
    )
    res = bundle_course(course, project_root=tmp_path, encoder="cpu", burn_subtitles=False)

    srt = (tmp_path / "out" / "subtitles" / "main.srt").read_text(encoding="utf-8")
    assert srt.index("第一集台词") < srt.index("第二集台词")
    assert res["missing_audio"] == ["ep1/IntroScene"]
    report = run("-i", str(res["final"]), "-vn", "-af", "silencedetect=noise=-50dB:d=0.2", "-f", "null", "-")
    ends = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", report)]
    assert ends and ends[0] == pytest.approx(2.0, abs=0.1)


def test_wrap_and_auto_split_captions_with_word_timings():
    wrapped = _wrap_cn_subtitle("把复变函数映射成复平面向量场，对数压缩后结构一目了然。", max_chars=16)
    assert "\n" in wrapped

    words = [
        {"text": "先看", "start": 0.0, "duration": 0.5},
        {"text": "第一句话", "start": 0.5, "duration": 1.0},
        {"text": "这里讲清楚了核心前提", "start": 1.5, "duration": 1.5},
        {"text": "再看", "start": 3.2, "duration": 0.5},
        {"text": "第二句话也足够长用于触发自动分条切分", "start": 3.7, "duration": 2.0},
    ]
    long_line = "先看第一句话，这里讲清楚了核心前提。再看第二句话，也足够长用于触发自动分条切分。"
    caps = auto_split_captions(long_line, g_start=10.0, speech_end=16.0, audio_duration=6.0, word_timings=words)
    assert len(caps) == 2
    assert caps[0][1] == pytest.approx(10.0)
    # 第二句命中 "再看" 的真实词级时间戳 10.0 + 3.2 = 13.2s
    assert caps[1][1] == pytest.approx(13.2)


def test_generate_subtitles_and_ffmeta(tmp_path: Path):
    spec = {
        "episode_id": "test_ep",
        "title": "测试集",
        "scenes": [
            {
                "class_name": "S1",
                "chapter_title": "第一章",
                "beats": [
                    {"id": "b1", "speech": "这是第一句测试台词。", "top_note": "严谨前提说明"}
                ],
            }
        ],
    }
    timeline = {
        "scenes": {
            "S1": {
                "total_duration": 5.0,
                "beats": [
                    {"beat_id": "b1", "start": 0.0, "end": 5.0, "audio_duration": 3.5}
                ],
            }
        }
    }
    files = generate_subtitles_and_chapters(spec, timeline, tmp_path)
    assert files["ass"].exists()
    assert files["ffmeta"].exists()
    ffmeta = files["ffmeta"].read_text(encoding="utf-8")
    assert "[CHAPTER]" in ffmeta
    assert "title=第一章" in ffmeta


def test_word_window_uses_word_timings_and_fallback():
    scene = SyncedMathScene.__new__(SyncedMathScene)
    scene._durations = {"b1": 5.0}
    scene._word_timings = {
        "b1": [
            {"text": "先看", "start": 0.0, "duration": 0.5},
            {"text": "核心", "start": 2.0, "duration": 0.4},
            {"text": "公式", "start": 2.4, "duration": 0.5},
        ]
    }
    scene._spoken_texts = {"b1": "先看核心公式"}
    scene.beats = {"b1": {"speech": "先看核心公式"}}

    s, e = scene.word_window("b1", "核心公式", span=0.20, portion=1.0)
    assert s == pytest.approx(0.4, abs=1e-3)
    assert e == pytest.approx(0.6, abs=1e-3)

    # 未命中关键词时按 fallback 回退
    s2, e2 = scene.word_window("b1", "不存在的词", fallback=(0.15, 0.35))
    assert (s2, e2) == (0.15, 0.35)


def test_geometry_audit_accepts_unset_opacity():
    square = Square(side_length=1.0)
    square.fill_opacity = None
    scene = SimpleNamespace(
        camera=SimpleNamespace(frame=Rectangle(width=14.2, height=8.0)), beats={}, mobjects=[square]
    )
    assert SyncedMathScene._audit_active_geometry(scene, "b1")["status"] == "PASS"


def test_build_course_site_generates_standalone_html(tmp_path: Path):
    spec_file = tmp_path / "ep_spec.yaml"
    spec_file.write_text(
        yaml.safe_dump(
            {
                "episode_id": "mini_ep",
                "title": "迷你测试课",
                "scenes": [
                    {
                        "class_name": "MiniScene",
                        "chapter_title": "第一节",
                        "brief": "这是题干摘要",
                        "answer": "答案是 42",
                        "beats": [{"id": "b1", "speech": "你好", "page": 12}],
                    }
                ],
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    bdir = tmp_path / "build" / "mini_ep"
    (bdir / "frames").mkdir(parents=True)
    (bdir / "video").mkdir(parents=True)
    (bdir / "video" / "final.mp4").write_bytes(b"fake")
    (bdir / "frames" / "timeline.json").write_text(
        json.dumps(
            {
                "scenes": {
                    "MiniScene": {
                        "total_duration": 4.0,
                        "beats": [{"beat_id": "b1", "start": 0.0, "end": 4.0, "audio_duration": 3.0}],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    course_yaml = tmp_path / "course.yaml"
    course_yaml.write_text(
        yaml.safe_dump(
            {
                "course_id": "demo_course",
                "title": "测试课程站",
                "site_dir": str(tmp_path / "site"),
                "episodes": [{"spec": str(spec_file), "build_dir": str(bdir)}],
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    out_html = build_course_site(course_yaml, project_root=tmp_path)
    assert out_html.exists()
    html = out_html.read_text(encoding="utf-8")
    assert "测试课程站" in html
    assert "答案是 42" in html
    assert "第一节" in html


def test_pedagogy_auditor_catches_fatigue_and_dry_walkthrough(tmp_path: Path):
    weak_spec = {
        "episode_id": "weak_ep",
        "pedagogy": {
            "strict": True,
            "max_consecutive_same_layout": 3,
            "max_consecutive_dry_walkthrough": 2,
            "key_terms": ["增广链"],
        },
        "scenes": [
            {
                "class_name": "S1",
                "beats": [
                    {"id": "b1", "stage": "walkthrough", "layout": "split_board", "speech": "先找增广链，算八减七。"},
                    {"id": "b2", "stage": "walkthrough", "layout": "split_board", "speech": "三号标二，四号标一。"},
                    {"id": "b3", "stage": "walkthrough", "layout": "split_board", "speech": "三条弧各加一，得到十三。"},
                    {"id": "b4", "stage": "walkthrough", "layout": "split_board", "speech": "再算九加五等于十四。"},
                ],
            }
        ],
    }
    report = audit_pedagogy(weak_spec, tmp_path)
    assert report["passed"] is False
    categories = {i["category"] for i in report["issues"]}
    assert "arc" in categories
    assert "layout_fatigue" in categories
    assert "reasoning_gap" in categories
    assert "term_intro" in categories
    assert (tmp_path / "pedagogy_report.md").exists()


def test_v04_pedagogy_blueprint_scores_100(tmp_path: Path):
    bp_path = PROJECT_ROOT / "specs" / "templates" / "v04_pedagogy_blueprint.yaml"
    spec = yaml.safe_load(bp_path.read_text(encoding="utf-8"))
    math_res = verify_spec(spec, tmp_path / "math.json")
    ped_res = audit_pedagogy(spec, tmp_path)
    assert math_res["passed"] is True
    assert ped_res["passed"] is True
    assert ped_res["score"] == 100
    assert ped_res["checkpoint_count"] == 1
    assert ped_res["has_cheat_sheet"] is True


def test_pedagogy_ui_components_build():
    b1 = make_invariant_banner("因为所有边权非负，绕道只可能更长。")
    b2 = make_misconception_card("反向弧是把货往回倒运", "反向弧是抵消原有顺向流量的换货改派")
    b3 = make_decision_flow([("求最大运量", "标号法"), ("求最短路且非负", "永久标号法")])
    bar_group, bar_fill = make_countdown_bar()
    assert len(b1) > 0 and len(b2) == 2 and len(b3) == 3 and len(bar_group) == 2 and bar_fill is not None


def test_course_site_v04_features_autopause_hints_cheatsheet(tmp_path: Path):
    spec_file = tmp_path / "v04_ep.yaml"
    spec_file.write_text(
        yaml.safe_dump(
            {
                "episode_id": "v04_ep",
                "title": "图与网络",
                "cheat_sheet": [{"condition": "求最大运量", "method": "标号法", "pitfall": "算最小割验算"}],
                "scenes": [
                    {
                        "class_name": "NetScene",
                        "chapter_title": "最大流",
                        "brief": "给定网络求最大流",
                        "hints": {
                            "identify": "看到容量上限选标号法",
                            "first_step": "源点标无穷大",
                            "answer": "最大流为 14",
                        },
                        "beats": [
                            {"id": "b1", "stage": "checkpoint", "speech": "反向弧要算进割吗？", "question": "反向弧算入割吗？", "why": "只算正向跨割弧"}
                        ],
                    }
                ],
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    bdir = tmp_path / "build" / "v04_ep"
    (bdir / "frames").mkdir(parents=True)
    (bdir / "video").mkdir(parents=True)
    (bdir / "video" / "final.mp4").write_bytes(b"fake")
    (bdir / "frames" / "timeline.json").write_text(
        json.dumps(
            {
                "scenes": {
                    "NetScene": {
                        "total_duration": 6.0,
                        "beats": [
                            {
                                "beat_id": "b1",
                                "start": 0.0,
                                "end": 6.0,
                                "audio_duration": 4.0,
                                "stage": "checkpoint",
                                "pause_point": True,
                                "pause_at": 5.8,
                                "challenge_question": "反向弧算入割吗？",
                            }
                        ],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    course_yaml = tmp_path / "course.yaml"
    course_yaml.write_text(
        yaml.safe_dump(
            {
                "course_id": "v04_site",
                "title": "运筹学 v0.4 工作台",
                "site_dir": str(tmp_path / "site"),
                "episodes": [{"spec": str(spec_file), "build_dir": str(bdir)}],
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    out_html = build_course_site(course_yaml, project_root=tmp_path)
    html = out_html.read_text(encoding="utf-8")
    assert "思考点自动暂停" in html
    assert "看到容量上限选标号法" in html
    assert "源点标无穷大" in html
    assert "最大流为 14" in html
    assert "3 秒选法决策速查卡" in html
    assert "反向弧算入割吗？" in html
