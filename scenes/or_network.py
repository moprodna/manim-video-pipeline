"""Build question seven with v0.3. Pass --pdf PATH to rebuild the linked player too."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import yaml

from pipeline.math_verifier import verify_spec
from scenes.or_course_script import BASE, SCRIPTS

ROOT = BASE / "07_v03"
VOICE = "zh-CN-YunxiNeural"
PACING = "slow"


# Arcs are keyed by their original direction, including when the search goes backwards.
CAPACITY = {"s1": 8, "s2": 7, "12": 5, "13": 9, "32": 2, "24": 9, "43": 6, "3t": 5, "4t": 10}
INITIAL = {"s1": 7, "s2": 5, "12": 4, "13": 3, "32": 0, "24": 9, "43": 1, "3t": 4, "4t": 8}
EXAM = {"s2": 12, "s1": 3, "s3": 5, "21": 2, "13": 4, "23": 3, "2t": 8, "3t": 13}
EXAM_INITIAL = {"s2": 10, "s1": 2, "s3": 3, "21": 1, "13": 3, "23": 2, "2t": 7, "3t": 8}
ROAD = {"12": 8, "13": 6, "14": 2, "32": 5, "34": 2, "43": 3, "36": 4, "46": 2,
        "62": 3, "65": 10, "25": 5, "57": 5, "67": 7}
TREE = {"12": 4, "13": 5, "14": 2, "23": 6, "25": 7, "34": 1, "35": 3, "36": 9,
        "37": 3, "47": 8, "56": 2, "58": 12, "67": 6, "68": 16, "78": 18}


def flow_states(capacity, initial, chains, side, checks):
    flow = initial.copy()
    states = []
    nodes = set("".join(capacity))
    for path, increase in [("", 0), *chains]:
        if path:
            changes = {}
            room = []
            for a, b in zip(path, path[1:]):
                if a + b in capacity:
                    room.append(capacity[a+b] - flow[a+b])
                    changes[a+b] = increase
                else:
                    room.append(flow[b+a])
                    changes[b+a] = -increase
            checks.append((f"增广链 {path}", "Min(" + ",".join(map(str, room)) + ")", increase))
            for arc, change in changes.items():
                flow[arc] += change
        balance = dict.fromkeys(nodes, 0)
        for (a, b), value in flow.items():
            assert 0 <= value <= capacity[a+b]
            balance[a] -= value
            balance[b] += value
        assert all(balance[u] == 0 for u in nodes - {"s", "t"})
        assert -balance["s"] == balance["t"]
        states.append(dict(edges=capacity, flow=flow.copy(), value=balance["t"], side=side))
    reached = {"s"}
    while True:
        before = reached.copy()
        for (a, b), value in flow.items():
            if a in reached and value < capacity[a+b]:
                reached.add(b)
            if b in reached and value > 0:
                reached.add(a)
        if reached == before:
            break
    assert reached == set(side)
    cut = [v for (a, b), v in capacity.items() if a in reached and b not in reached]
    checks.append(("最小割与终图流量", "+".join(map(str, cut)), states[-1]["value"]))
    return states


def distances(edges, order, expected, checks, *, undirected=False):
    nodes = sorted(set("".join(edges)))
    costs = edges.copy()
    if undirected:
        costs.update({k[::-1]: v for k, v in edges.items()})
    dist = dict.fromkeys(nodes, "∞")
    dist["1"] = 0
    paths = {"1": "1"}
    states = []
    for count in range(len(order)+1):
        fixed = order[:count]
        states.append(dict(edges=edges, dist=dist.copy(), paths=paths.copy(), fixed=fixed))
        if count == len(order):
            break
        u = order[count]
        candidates = [d for v, d in dist.items() if v not in fixed and d != "∞"]
        assert dist[u] == min(candidates)
        for v in nodes:
            if v in fixed or u + v not in costs:
                continue
            candidate = dist[u] + costs[u+v]
            if dist[v] == "∞" or candidate < dist[v]:
                dist[v] = candidate
                paths[v] = paths[u] + v
    for v, length in expected.items():
        route = paths[v]
        assert dist[v] == length
        terms = [str(costs[a+b]) for a, b in zip(route, route[1:])]
        checks.append((f"最短路 {route}", "+".join(terms), length))
    return states


def prepare(chapters, spec):
    checks = [("二号换货", "5+4", "6+3"), ("三号换货", "4+1", "5+0"),
              ("负权边", "Min(5, 8-5)", 3)]
    models = {
        "flow": flow_states(CAPACITY, INITIAL, [("s13t", 1), ("s2134t", 1)], "s123", checks),
        "zero": flow_states(CAPACITY, dict.fromkeys(CAPACITY, 0),
                            [("s13t", 5), ("s24t", 7), ("s124t", 2)], "s123", checks),
        "exam": flow_states(EXAM, EXAM_INITIAL, [("s2t", 1), ("s213t", 1), ("s3t", 2),
                                                  ("s123t", 1)], "s", checks),
        "road": distances(ROAD, "146327", {"7": 11}, checks),
        "tree": distances(TREE, "14325768", dict(zip("2345678", [4, 3, 2, 6, 8, 6, 18])),
                          checks, undirected=True),
        "negative": [dict(edges={"s1": 5, "s2": 8, "21": -5})],
    }
    boards = {}
    for chapter, scene in zip(chapters, spec["scenes"], strict=True):
        keys = list(dict.fromkeys(b["board"] for b in scene["beats"]))
        for key, step in zip(keys, chapter["steps"], strict=True):
            model = chapter["model"]
            snapshot = models[model][step.get("state", chapter.get("state", 0))]
            assert len(step["lines"]) == 3
            if "quiz" in step:
                quiz = step["quiz"]
                assert len(quiz["why"]) == len(quiz["options"]) > quiz["correct"] >= 0
            for arc in step.get("focus", "").split():
                assert arc in snapshot["edges"] or arc[::-1] in snapshot["edges"]
            boards[key] = dict(**step, **snapshot, model=model, chapter=chapter["title"])
    spec["boards_dir"] = (ROOT / "boards").as_posix()
    spec["math_checks"] = [
        dict(id=f"n{i}", description=name, lhs=str(lhs), rhs=str(rhs))
        for i, (name, lhs, rhs) in enumerate(checks)
    ]
    report = verify_spec(spec, ROOT / "reports/math_verify_report.json")
    assert report["passed"], report["symbolic_summary"]
    print(len(checks), "checks passed,", len(boards), "boards", flush=True)
    (ROOT / "spec.yaml").write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (ROOT / "boards.json").write_text(json.dumps(boards, ensure_ascii=False), encoding="utf-8")


def write_episode(chapters, spec):
    timeline = json.loads((ROOT / "frames/timeline.json").read_text(encoding="utf-8"))["scenes"]
    episode = dict(title="图与网络", src=f"{ROOT.name}/video/final.mp4", paper=221, chapters=[])
    offset = 0.0
    for chapter, scene in zip(chapters, spec["scenes"], strict=True):
        record = timeline[scene["class_name"]]
        steps = []
        for entry, beat in zip(record["beats"], scene["beats"], strict=True):
            assert entry["beat_id"] == beat["id"]
            index = int(beat["board"].split("_")[-1])
            if index == len(steps):
                step = chapter["steps"][index]
                at = round(offset + entry["start"], 3)
                item = dict(at=at, title=step["title"], page=step["page"])
                if "quiz" in step:
                    item["quiz"] = step["quiz"]
                steps.append(item)
        assert len(steps) == len(chapter["steps"])
        group = "最大流与最小割" if chapter["model"] in ("flow", "zero", "exam") else "最短路"
        episode["chapters"].append(dict(title=chapter["title"], group=group, start=steps[0]["at"], steps=steps,
                                        core=chapter.get("core", False), recalled=chapter.get("recalled", False),
                                        brief=chapter["brief"], answer=chapter["answer"]))
        offset += record["actual_frames"] / record["fps"]
    episode["duration"] = offset
    (ROOT / "episode.json").write_text(json.dumps(episode, ensure_ascii=False), encoding="utf-8")


def read_script():
    chapters = yaml.safe_load((SCRIPTS / "topic7_slow.yaml").read_text(encoding="utf-8"))
    spec = dict(episode_id=f"or_course/{ROOT.name}", title="图与网络 · 跟练",
                scene_file="scenes/or_network_scene.py", scenes=[], math_checks=[],
                tts=dict(voice=VOICE, trim_trailing_silence=True, two_pass_loudness=True))
    for index, chapter in enumerate(chapters):
        scene = dict(class_name=f"Lesson{index:02}", chapter_title=chapter["title"], beats=[],
                     brief=chapter["brief"], answer=chapter["answer"], page=chapter["steps"][0]["page"])
        spec["scenes"].append(scene)
        for i, step in enumerate(chapter["steps"]):
            key = f"net_{index:02}_{i:02}"
            sentences = step["say"].split("|")
            assert len(sentences) == 2, key
            for word in step["sync"].values():
                if sum(line.count(word) for line in sentences) != 1:
                    raise ValueError(f"{key}: 配音关键词「{word}」应只出现一次")
            for j, text in enumerate(sentences):
                assert len(text) <= 28, text
                tag = hashlib.sha1(f"{VOICE}/{PACING}/{text}".encode()).hexdigest()[:10]
                beat = dict(id=f"{key}_{j}_{tag}", board=key, speech=text, tts_override=text)
                beat["sync"] = {name: word for name, word in step["sync"].items() if word in text}
                if not j and (not i or step["page"] != chapter["steps"][i-1]["page"]):
                    source = "往年题" if chapter["model"] == "exam" else "课件"
                    beat["top_note"] = f"{source}第 {step['page']} 页"
                beat["breath_time"] = 0.18
                if j == 1:
                    beat["breath_time"] = 0.85 if i == len(chapter["steps"])-1 else 0.5
                    if "quiz" in step:
                        beat["breath_time"] = 1.85
                scene["beats"].append(beat)
    return chapters, spec


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", default="all", choices=(
        "all", "prepare", "audio", "boards", "render", "qa", "compose", "captions", "episode"))
    parser.add_argument("--encoder", default="auto", choices=("auto", "cpu", "nvenc"))
    parser.add_argument("--workers", default=3, type=int)
    parser.add_argument("--pdf", type=Path)
    args = parser.parse_args()
    chapters, spec = read_script()
    ROOT.mkdir(parents=True, exist_ok=True)
    prepare(chapters, spec)
    if args.stage in ("all", "boards"):
        subprocess.run(["node", "scenes/or_network_boards.cjs", str(ROOT)], check=True)
    stage = {"all": "run", "audio": "tts", "captions": "compose"}.get(args.stage, args.stage)
    if stage in ("run", "tts", "render", "qa", "compose"):
        cmd = [sys.executable, "-m", "pipeline.cli", stage, str(ROOT / "spec.yaml")]
        if stage in ("run", "tts", "render"):
            cmd.extend(["--pacing", PACING])
        if stage in ("run", "tts"):
            cmd.append("--strict-tts")
        if stage in ("run", "render"):
            cmd.extend(["-q", "h", "--workers", str(args.workers)])
        if stage in ("run", "render", "compose"):
            cmd.extend(["--encoder", args.encoder])
        subprocess.run(cmd, check=True)
    if stage in ("run", "compose", "episode"):
        write_episode(chapters, spec)
        if args.pdf:
            from scenes.or_course_player import build
            print(build(pdf=args.pdf).resolve())
