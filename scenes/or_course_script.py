"""Build the seven narrated lessons from the course units and the checked scripts."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path

import yaml

from pipeline.env_bootstrap import ensure_ffmpeg
from pipeline.math_verifier import verify_spec
from pipeline.tts_engine import PACING_PRESETS, _synth_edge_tts, generate_episode_tts

BASE = Path("build/or_course")
SCRIPTS = Path("specs/or_course")
# libass truncates floating-point timestamps to milliseconds. Sample inside the
# same millisecond, then restore the original presentation time for the encoder.
SUBTITLE_FILTER = "settb=1/1000000,setpts=PTS+500,ass=subtitles/combined.ass,setpts=PTS-500"
TOPICS = ["线性规划", "灵敏度分析", "运输问题", "整数规划", "指派问题", "动态规划", "图与网络"]
# Put the core problems first. Each chapter can be replayed on its own.
SECTIONS = [
    ([0, 1], [20, 21]),
    ([4, 2, 3], [22, 23, 5, 24]),
    ([6, 7, 8], [25, 26, 27, 28, 29, 30]),
    ([9, 10], [31, 32]),
    ([11, 12, 13], [33, 34]),
    ([14, 15, 16], [35, 36]),
    ([17, 18, 19], [37, 38]),
]
TITLES = {
    0: "生产计划 · 图解与单纯形法", 1: "混合约束写对偶", 2: "资源量变动", 3: "新增约束",
    4: "价值系数的允许范围", 5: "改列与加列", 6: "产大于销", 7: "产小于销",
    8: "两种初始方案对比", 9: "分枝定界法", 10: "割平面法", 11: "匈牙利法 · 翻译任务",
    12: "独立零不足", 13: "利润最大化与禁派", 14: "设备分配", 15: "生产与存储",
    16: "机器负荷", 17: "最大流与最小割", 18: "单终点最短路", 19: "到各点的最短路",
    20: "混合约束标准化", 21: "解的判别", 22: "对偶单纯形法", 23: "判断是否换基",
    24: "改列与加列变式", 25: "最小元素法", 26: "最大差额法", 27: "位势法 · 方案 38",
    28: "闭回路法 · 方案 38", 29: "位势法 · 方案 34", 30: "闭回路法 · 方案 34",
    31: "逐枝图解", 32: "连续加两次割", 33: "打勾与划线", 34: "补虚拟任务",
    35: "逐个状态填表", 36: "机器负荷的临界条件", 37: "从零流开始", 38: "负权边",
}


def spoken(line):
    for sub, digit in zip("₀₁₂₃₄₅₆₇₈₉", "零一二三四五六七八九"):
        line = line.replace(sub, digit)
    return line.replace("x", "艾克斯").replace("y", "歪")


def prepare(number):
    units = json.loads((BASE / "units.json").read_text(encoding="utf-8"))
    script = yaml.safe_load((SCRIPTS / f"topic{number}.yaml").read_text(encoding="utf-8"))
    core, extra = SECTIONS[number - 1]
    assert set(script) == set(core + extra)
    root = BASE / f"{number:02}"
    root.mkdir(parents=True, exist_ok=True)
    spec = dict(episode_id=f"or_course/{number:02}", title=TOPICS[number - 1],
                scene_file="scenes/or_course.py", math_checks=[], scenes=[],
                tts=dict(voice="zh-CN-YunxiNeural", trim_trailing_silence=True, two_pass_loudness=True))
    for uid in core + extra:
        unit = units[uid]
        assert unit["num"] == number
        kind = "母题" if uid in core else "分支"
        scene = dict(class_name=f"Lesson{uid:02}", chapter_title=f"{kind} · {TITLES[uid]}", beats=[])
        spec["scenes"].append(scene)
        for j, (desc, lhs, rhs) in enumerate(script[uid]["checks"]):
            spec["math_checks"].append(dict(id=f"q{uid}_{j}", description=desc, lhs=str(lhs), rhs=str(rhs)))
        for i, (step, line) in enumerate(zip(unit["steps"], script[uid]["lines"], strict=True)):
            tag = f"{uid:02}_{i:02}"
            for k, sentence in enumerate(line.split("|")):
                sentence = sentence.strip()
                assert sentence and len(sentence) <= 29, (uid, i, sentence)
                text = spoken(sentence)
                digest = hashlib.sha1(text.encode()).hexdigest()[:8]
                beat = dict(id=f"s{tag}_{k}_{digest}", board=tag, speech=sentence, tts_override=text)
                if k == 0 and (i == 0 or step["phase"] != unit["steps"][i - 1]["phase"]):
                    source = "变式参考" if uid in (20, 23, 24, 32, 34, 37) else "课件"
                    beat["top_note"] = f"{source}第 {step['p']} 页  ·  {step['phase']}"
                scene["beats"].append(beat)
    out = yaml.safe_dump(spec, allow_unicode=True, sort_keys=False)
    (root / "spec.yaml").write_text(out, encoding="utf-8")
    report = verify_spec(spec, root / "reports/math_verify_report.json")
    if not report["passed"]:
        raise ValueError([r for r in report["symbolic_checks"] if not r["passed"]])
    print(number, spec["title"], len(spec["math_checks"]), "checks passed", flush=True)
    return root, spec


async def synthesize(spec, folder, pacing="standard"):
    """Fill the pipeline's MP3 cache atomically, retrying transient service errors."""
    folder.mkdir(parents=True, exist_ok=True)
    limit = asyncio.Semaphore(4)
    voice = spec["tts"]["voice"]
    rate = PACING_PRESETS[pacing]["edge_rate"]

    async def save(beat):
        out = folder / (beat["id"] + ".mp3")
        if out.exists() and out.stat().st_size > 1024:
            return
        part = out.with_suffix(".part")
        async with limit:
            for attempt in range(5):
                try:
                    await _synth_edge_tts(beat["tts_override"], part, voice, rate)
                    if part.stat().st_size < 1024:
                        raise ValueError("empty audio")
                    os.replace(part, out)
                    return
                except Exception as err:
                    print(beat["id"], type(err).__name__, str(err)[:70], flush=True)
                    if attempt == 4:
                        raise
                    await asyncio.sleep(2 ** attempt)
    await asyncio.gather(*(save(b) for s in spec["scenes"] for b in s["beats"]))


def audio(number):
    root, spec = prepare(number)
    folder = root / "audio"
    asyncio.run(synthesize(spec, folder))
    # Beat ids carry a text digest, so files written by synthesize() can be trusted as they are.
    result = generate_episode_tts(spec, folder, trust_existing=True)
    print(number, result["engine"], len(result["beats"]), sum(result["beats"].values()), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("topics", nargs="+", type=int)
    args = parser.parse_args()
    ensure_ffmpeg()
    for n in args.topics:
        audio(n)
