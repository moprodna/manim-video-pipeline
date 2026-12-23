"""Build a self-contained chapter index beside the seven course videos."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from scenes.or_course_script import BASE, SECTIONS, TITLES, TOPICS

# 原课件第 205 页列出练习的起始页，第 224 页记录 23 级题型。
PAPER_PAGES = (206, 208, 211, 214, 216, 218, 221)
RECALLED = {0, 1, 4, 2, 3, 6, 10, 13, 16, 17}


def read_course(root: Path) -> list[dict]:
    units = json.loads((root / "units.json").read_text(encoding="utf-8"))
    episodes = []
    for number, (name, (core, extra)) in enumerate(zip(TOPICS, SECTIONS, strict=True), 1):
        folder = f"{number:02}"
        timeline = root / folder / "frames" / "timeline.json"
        scenes = json.loads(timeline.read_text(encoding="utf-8"))["scenes"]
        chapters = []
        offset = 0.0
        for uid in core + extra:
            unit = units[uid]
            scene = scenes[f"Lesson{uid:02}"]
            steps = []
            # The script names each sentence s{unit}_{board}_{sentence}_{digest}.
            # Only the first sentence of a board changes the page and step title.
            for beat in scene["beats"]:
                tag, board, *_ = beat["beat_id"].split("_")
                index = int(board)
                if tag != f"s{uid:02}" or index not in (len(steps), len(steps) - 1):
                    raise ValueError(f"{timeline}: unexpected beat {beat['beat_id']}")
                if index == len(steps):
                    step = unit["steps"][index]
                    steps.append(dict(at=round(offset + beat["start"], 3),
                                      page=step["p"], title=step["title"]))
            if not steps or len(steps) != len(unit["steps"]):
                raise ValueError(f"{timeline}: incomplete timeline for {TITLES[uid]}")
            chapters.append(dict(title=TITLES[uid], core=uid in core, recalled=uid in RECALLED,
                                 start=round(offset, 3),
                                 brief=unit["brief"], answer=unit["result"], steps=steps))
            offset += scene["total_duration"]
        episodes.append(dict(title=name, src=f"{folder}/video/final.mp4", paper=PAPER_PAGES[number-1],
                             duration=round(offset, 3), chapters=chapters))
    return episodes


def build(root: Path = BASE, pdf: Path | None = None) -> Path:
    course = json.dumps(read_course(root), ensure_ascii=False, separators=(",", ":"))
    target = root / "index.html"
    source = pdf.resolve(strict=True).as_uri() if pdf else ""
    guided = None
    lesson = "null"
    for folder in ("07_v03", "07_slow"):
        candidate = root / folder
        metadata = candidate / "episode.json"
        if metadata.is_file() and (candidate / "video/final.mp4").is_file():
            guided = candidate
            lesson = metadata.read_text(encoding="utf-8")
            break
    content = PAGE.replace("__COURSE__", course.replace("<", "\\u003c"))
    content = content.replace("__GUIDED__", lesson.replace("<", "\\u003c")).replace("__PDF__", json.dumps(source))
    target.write_text(content.replace("__BASE__", "./").replace("__PRACTICE__", "false"), encoding="utf-8")
    if guided is not None:
        practice = content.replace("__BASE__", "../").replace("__PRACTICE__", "true")
        (guided / "index.html").write_text(practice, encoding="utf-8")
    return target


PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<base href="__BASE__">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>运筹学 · 母题精讲</title>
<style>
:root {
  color-scheme: dark;
  --page: #10161e;
  --surface: #19232f;
  --line: #303d4b;
  --ink: #eff5fa;
  --soft: #a6b8c9;
  --accent: #83dbed;
  --active: #203d4d;
  font: 16px/1.6 "Instrument Sans", "Microsoft YaHei UI", "PingFang SC", sans-serif;
}
* { box-sizing: border-box; }
body { margin: 0; color: var(--ink); background: var(--page); }
h1, h2, h3, p { margin: 0; }
button, input, summary, select { color: inherit; font: inherit; }
button, summary { cursor: pointer; }
button { border: 0; padding: 0; background: none; }
button:disabled { cursor: default; opacity: .38; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.wrap { width: min(95%, 1536px, 147vh + 340px); margin: auto; }
header { border-bottom: 1px solid var(--line); }
header .wrap { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0 32px; }
h1 { font-size: 1.34rem; letter-spacing: .05em; line-height: 1.2; padding-block: 20px; }
h1 span { color: var(--accent); font-size: .8em; font-weight: 500; margin-left: .6em; }
.brand { display:flex; align-items:center; gap:21px; }
#core { text-decoration:none; color:var(--accent); font-size:.88rem; border:1px solid #395569; border-radius:7px; padding:6px 12px; white-space:nowrap }
#core:hover { background:var(--active); }
nav { display: flex; gap: clamp(18px, 2.1vw, 40px); overflow-x: auto; }
nav button {
  flex-shrink: 0; color: var(--soft); border-bottom: 3px solid transparent;
  padding: 22px 0 19px; font-weight: 550; transition: color .15s;
}
nav button:hover { color: var(--ink); }
nav button[aria-current] { border-color: var(--accent); color: var(--accent); }
main { display: grid; grid-template-columns: minmax(0, 1fr) clamp(307px, 24vw, 365px); gap: 24px; padding-block: 26px; }
.sidebar { display: grid; gap: 14px; align-self: start; min-width: 0; }
#editions:not([hidden]) { display: flex; align-items: center; gap: 5px; font-size: .9rem; }
#editions button { padding: 7px 10px; border-radius: 6px; color: var(--soft); }
#editions button[aria-pressed=true] { color: var(--accent); background: var(--active); }
#editions label { margin-left: auto; cursor: pointer; }
#practice { vertical-align: middle; accent-color: var(--accent); width: 16px; height: 16px; }
#quiz { background: #182d38; border: 1px solid #376375; padding: 16px; border-radius: 12px; }
#question { font-size: 1.05rem; }
#options { display: grid; gap: 8px; margin: 12px 0; }
#options button { text-align: left; border: 1px solid #425564; border-radius: 7px; padding: 9px 12px; background: var(--page); }
#options button:hover { border-color: var(--accent); }
#options button[aria-pressed=true], #feedback { color: #ffce86; border-color: currentColor; }
#options button[aria-pressed=true].right, #feedback.right { color: #83e2c7; }
#continue { color: var(--page); background: var(--accent); border-radius: 6px; margin-top: 8px; padding: 7px 16px; font-weight: 600; }
.video { container-type: inline-size; }
/* Leave the video's burned-in subtitles above native controls, even when paused. */
video {
  width: 100%; aspect-ratio: 16 / 9; height: calc(56.25cqw + 62px); object-position: top;
  display: block; background: #080b0f; border-radius: 10px;
}
#error { background: var(--surface); padding: 12px; border-radius: 8px; color: #ffe5ae; }
#stepBar, .arrows, .heading, .chapter { display: flex; align-items: center; gap: 12px; }
#stepBar { margin-block: 12px; border-bottom: 1px solid var(--line); padding: 0 0 12px; }
#page { white-space: nowrap; color: var(--accent); font-size: .9rem; text-underline-offset: 4px; }
#stepTitle { line-height: 1.5; font-size: .95rem; border: none; background: var(--page); max-width: 53%; cursor: pointer; }
#paper { color:var(--accent); text-underline-offset:4px; font-size:.9rem; margin-left:auto; white-space:nowrap }
#problem h2 { display:flex; flex-wrap:wrap; align-items:baseline; row-gap:6px; }
.arrows { margin-left: auto; gap: 8px; flex-shrink: 0; }
.num { font: .84rem/1.5 "IBM Plex Mono", Consolas, monospace; color: var(--soft); white-space: nowrap; }
.arrows button {
  width: 34px; height: 34px; display: grid; place-items: center;
  border-radius: 7px; background: var(--surface); border: 1px solid var(--line);
}
.arrows button::before {
  content: ""; width: 7px; height: 7px; border: solid currentColor; border-width: 0 2px 2px 0;
  transform: translateX(2px) rotate(135deg);
}
.arrows #next::before { transform: translateX(-2px) rotate(-45deg); }
.arrows button:enabled:hover { color: var(--accent); border-color: currentColor; }
#problem { padding: 5px 0 10px; }
#problem h2 { font-size: 1.22rem; }
#kind { color: #f6cc87; font-size: .88rem; margin-right: 12px; }
#brief, #answer { margin-top: 10px; color: #d3dfe9; line-height: 1.8; text-wrap: pretty; }
details { margin-top: 12px; }
summary { width: fit-content; color: var(--accent); font-size: .94rem; }
details[open] summary .closed, details:not([open]) summary .opened { display: none; }
#answer { border-left: 2px solid var(--accent); padding-left: 15px; }
aside { background: var(--surface); border: 1px solid var(--line); border-radius: 12px; padding: 19px; align-self: start; }
.heading { justify-content: space-between; }
.heading h2 { font-size: 1.05rem; }
input[type=search] {
  display: block; width: 100%; background: var(--page); border: 1px solid var(--line);
  border-radius: 7px; padding: 10px 12px; margin-top: 15px; font-size: .9rem;
}
input::placeholder { color: var(--soft); }
.modes { display:flex; gap:16px; align-items:center; border-bottom:1px solid var(--line); margin-top:8px; }
.modes button { color:var(--soft); padding:9px 0; font-size:.9rem; border-bottom:2px solid transparent; }
.modes button[aria-pressed=true] { color:var(--accent); border-bottom-color:var(--accent); }
#directory { max-height: max(420px, calc(100vh - 235px)); overflow: auto; margin: 0 -7px; padding: 0 7px 2px; }
h3, #directory p { margin: 19px 0 7px; font-size: .83rem; font-weight: 500; color: var(--soft); }
.chapter {
  width: 100%; position: relative; justify-content: space-between; text-align: left;
  font-size: .94rem; line-height: 1.45; padding: 12px 10px; margin-top: 3px; border-radius: 6px;
}
.chapter:hover { background: #243442; }
.chapter[aria-current] { background: var(--active); color: var(--accent); }
.chapter[aria-current] .num { color: inherit; }
.chapter[aria-current]::after {
  content: ""; height: 2px; position: absolute; bottom: 0; left: 0;
  background: var(--accent); width: var(--progress, 0%);
}
@media (max-width: 1170px) {
  header .wrap { display: block; }
  .brand {justify-content:space-between; padding-top:10px;}
  .brand h1 {padding:9px 0;}
  h1 { padding-block: 16px 4px; }
  nav { justify-content: space-between; }
  nav button { padding: 12px 0 10px; }
  main { gap: 15px; padding-block: 16px; }
  aside { padding: 15px; }
}
@media (max-width: 830px) {
  .wrap { width: min(93%, 730px); }
  main { grid-template-columns: minmax(0, 1fr); row-gap: 0; }
  main > section, .sidebar { display: contents; }
  #editions { order: -3; margin-bottom: 12px; }
  .video { order: -2; }
  #quiz { order: -1; margin-top: 12px; }
  aside { margin-top: 14px; }
  nav { font-size: .92rem; }
  #directory { max-height: none; }
  .chapter { padding-block: 14px; }
  #stepBar { flex-wrap: wrap; gap: 6px 12px; }
  #stepTitle { order: 2; width: 100%; max-width:100%; }
  #problem h2 { font-size: 1.09rem; }
  #brief, #answer { font-size: .95rem; }
}
@media (max-width: 605px) {
  .brand { gap:8px; }
  .brand h1 { font-size:1.02rem; }
  #core { font-size:.79rem; padding:5px 8px; }
  nav { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0 4px; }
  nav button { padding: 9px 0 7px; }
}
</style>
</head>
<body>
<header>
  <div class="wrap">
    <div class="brand">
      <h1>运筹学<span>母题精讲</span></h1>
      <a id="core" href="core/final.mp4" target="_blank" rel="noopener">▶ 19 道母题连播</a>
    </div>
    <nav aria-label="选择专题"></nav>
  </div>
</header>
<main class="wrap">
  <section aria-label="视频与自测">
    <div class="video">
      <video controls playsinline preload="auto" aria-label="课程视频"></video>
      <p id="error" role="alert" hidden></p>
    </div>
    <div id="stepBar">
      <a id="page" target="_blank" rel="noopener"></a>
      <select id="stepTitle" aria-label="跳到指定演算步骤"></select>
      <div class="arrows">
        <button id="prev" type="button" title="上一步" aria-label="上一步"></button>
        <span class="num" id="counter"></span>
        <button id="next" type="button" title="下一步" aria-label="下一步"></button>
      </div>
    </div>
    <article id="problem">
      <h2><span id="kind"></span><span id="title"></span><a id="paper" target="_blank" rel="noopener" hidden></a></h2>
      <p id="brief"></p>
      <details>
        <summary><span class="closed">查看答案</span><span class="opened">收起答案</span></summary>
        <p id="answer"></p>
      </details>
    </article>
  </section>
  <div class="sidebar">
    <div id="editions" hidden>
      <button id="guided" aria-pressed="true">逐步精讲</button>
      <button id="original" aria-pressed="false">原版</button>
      <label><input type="checkbox" id="practice"> 跟练 · 到题暂停</label>
    </div>
    <section id="quiz" aria-labelledby="question" hidden>
      <h2 id="question" aria-live="polite"></h2>
      <div id="options"></div>
      <p id="feedback" role="status"></p>
      <button id="continue">继续讲解</button>
    </section>
    <aside aria-label="课程目录">
      <div class="heading">
        <h2 id="episode"></h2>
        <span class="num" id="duration"></span>
      </div>
      <input type="search" id="search" aria-label="在全课查找题型或方法" placeholder="在全课查找题型或方法">
      <div class="modes">
        <button id="all" aria-pressed="true">本集目录</button>
        <button id="recalled" aria-pressed="false" title="课件第 224 页">23 级题型回忆</button>
      </div>
      <div id="directory"></div>
    </aside>
  </div>
</main>
<script>
"use strict";
const course = __COURSE__;
const guided = __GUIDED__;
const original = course[6];
const practiceEntry = __PRACTICE__;
if (guided) course[6] = guided;
const pdf = __PDF__;
const byId = id => document.getElementById(id);
const video = document.querySelector("video");
const nav = document.querySelector("nav");
const search = byId("search");
const directory = byId("directory");
const details = document.querySelector("details");
const practice = byId("practice");
const quiz = byId("quiz");
practice.checked = practiceEntry;
const narrow = window.matchMedia("(max-width: 830px)");
let currentEpisode;
let currentChapter;
let currentStep;
let pendingSeek = null;
let recalled = false;
const chapterButtons = new Map();
let quizTimer;
let promptedStep;

function clock(seconds) {
  const total = Math.floor(seconds);
  return String(Math.floor(total / 60)).padStart(2, "0") + ":" + String(total % 60).padStart(2, "0");
}

function append(parent, tag, text, className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  parent.append(node);
  return node;
}

function renderDirectory() {
  const query = search.value.trim().toLowerCase();
  byId("all").setAttribute("aria-pressed", !recalled && !query);
  byId("recalled").setAttribute("aria-pressed", recalled);
  const exact = query && course.some(episode =>
    episode.chapters.some(chapter => chapter.title.toLowerCase() === query));
  directory.replaceChildren();
  chapterButtons.clear();
  for (const episode of course) {
    if (!query && !recalled && episode !== currentEpisode) continue;
    let group;
    for (const chapter of episode.chapters) {
      if (recalled && !chapter.recalled) continue;
      if (exact && chapter.title.toLowerCase() !== query) continue;
      if (query && !exact) {
        const terms = [episode.title, chapter.title, chapter.brief, ...chapter.steps.map(step => step.title)];
        if (!terms.some(text => text.toLowerCase().includes(query))) continue;
      }
      const label = chapter.group ?? (chapter.core ? "核心母题" : "方法与变式");
      if (group !== label) {
        group = label;
        append(directory, "h3", recalled ? episode.title : query ? episode.title + " · " + label : label);
      }
      const button = append(directory, "button", chapter.title, "chapter");
      append(button, "span", clock(Math.round(chapter.start)), "num");
      button.addEventListener("click", () => jump(episode, chapter));
      chapterButtons.set(chapter, button);
    }
  }
  if (!chapterButtons.size) append(directory, "p", "没有找到相关题型，试试更短的关键词。");
  directory.scrollTop = 0;
  markChapter();
}

function markChapter() {
  for (const [chapter, button] of chapterButtons) {
    if (chapter === currentChapter) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
  const selected = chapterButtons.get(currentChapter);
  if (!selected || search.value || narrow.matches) return;
  const box = directory.getBoundingClientRect();
  const row = selected.getBoundingClientRect();
  if (row.bottom > box.bottom) directory.scrollTop += row.bottom - box.bottom;
  else if (row.top < box.top) directory.scrollTop -= box.top - row.top;
}

function showQuiz({question, options, correct, why}) {
  const choices = byId("options");
  const feedback = byId("feedback");
  byId("question").textContent = question;
  feedback.textContent = "";
  choices.replaceChildren();
  options.forEach((text, index) => {
    const choice = append(choices, "button", text);
    choice.setAttribute("aria-pressed", "false");
    choice.addEventListener("click", () => {
      for (const button of choices.children) button.setAttribute("aria-pressed", button === choice);
      const right = index === correct;
      choice.classList.toggle("right", right);
      feedback.classList.toggle("right", right);
      feedback.textContent = right ? "答对了！" + why[index].replace(/^对，/, "") : "再想想。" + why[index];
    });
  });
  quiz.hidden = false;
  const reveal = () => quiz.scrollIntoView({block: "nearest"});
  if (document.fullscreenElement === video) document.exitFullscreen().then(reveal);
  else reveal();
}

function scheduleQuiz(step, end, time) {
  clearTimeout(quizTimer);
  // Replaying a step arms its question again. Resuming from its pause must not.
  const delay = end - 0.5 - time;
  if (promptedStep && (step !== promptedStep || delay > 0.25)) {
    promptedStep = null;
    quiz.hidden = true;
  }
  if (!practice.checked || !step.quiz || promptedStep || video.paused || video.seeking) return;
  if (delay > 0.01) {
    // timeupdate alone may skip the pause point at faster playback rates.
    quizTimer = setTimeout(() => sync(video.currentTime), delay * 1000 / video.playbackRate);
    return;
  }
  promptedStep = step;
  video.pause();
  showQuiz(step.quiz);
}

function sync(time) {
  const chapters = currentEpisode.chapters;
  const index = Math.max(0, chapters.findLastIndex(chapter => chapter.start <= time));
  const chapter = chapters[index];
  if (chapter !== currentChapter) {
    currentChapter = chapter;
    details.open = false;
    byId("kind").textContent = chapter.core ? "母题" : "方法与变式";
    byId("title").textContent = chapter.title;
    byId("brief").textContent = chapter.brief;
    byId("answer").textContent = chapter.answer;
    const selector = byId("stepTitle");
    selector.replaceChildren();
    for (const step of chapter.steps) append(selector, "option", step.title).value = step.at;
    markChapter();
  }
  const stop = chapters[index + 1]?.start ?? currentEpisode.duration;
  const completed = Math.min(1, (time - chapter.start) / (stop - chapter.start));
  directory.style.setProperty("--progress", completed * 100 + "%");
  const stepIndex = Math.max(0, chapter.steps.findLastIndex(step => step.at <= time));
  const step = chapter.steps[stepIndex];
  scheduleQuiz(step, chapter.steps[stepIndex + 1]?.at ?? stop, time);
  if (step === currentStep) return;
  currentStep = step;
  byId("page").textContent = "课件第 " + step.page + " 页";
  if (pdf) byId("page").href = pdf + "#page=" + step.page;
  byId("stepTitle").selectedIndex = stepIndex;
  byId("counter").textContent = stepIndex + 1 + " / " + chapter.steps.length;
  byId("prev").disabled = stepIndex === 0;
  byId("next").disabled = stepIndex + 1 === chapter.steps.length;
}

function seek(time) {
  // A small offset lands within the new frame even after millisecond rounding.
  const target = time === 0 ? 0 : time + 0.035;
  sync(target);
  if (video.readyState === 0) pendingSeek = target;
  else {
    pendingSeek = null;
    video.currentTime = target;
  }
}

function jump(episode, chapter) {
  const switched = episode !== currentEpisode;
  const wasPlaying = !video.paused;
  const resetSearch = search.value !== "";
  if (switched) {
    currentEpisode = episode;
    byId("error").hidden = true;
    byId("episode").textContent = episode.title;
    byId("duration").textContent = clock(episode.duration);
    byId("editions").hidden = !guided || episode !== course[6];
    byId("guided").setAttribute("aria-pressed", episode === guided);
    byId("original").setAttribute("aria-pressed", episode === original);
    practice.parentElement.hidden = episode !== guided;
    if (pdf) {
      const paper = byId("paper");
      paper.href = pdf + "#page=" + episode.paper;
      paper.textContent = "同类真题 · 第 " + episode.paper + " 页 ↗";
      paper.hidden = false;
    }
    for (const [i, tab] of [...nav.children].entries()) {
      if (course[i] === episode) {
        tab.setAttribute("aria-current", "true");
        nav.scrollLeft = tab.offsetLeft - nav.offsetLeft - (nav.clientWidth - tab.offsetWidth) / 2;
      } else tab.removeAttribute("aria-current");
    }
    video.src = episode.src;
    video.load();
  }
  if (switched || resetSearch) {
    search.value = "";
    renderDirectory();
  }
  details.open = false;
  seek(chapter.start);
  if (switched && wasPlaying) video.play().catch(() => {});
  if (narrow.matches && video.getBoundingClientRect().top < 0) video.scrollIntoView();
}

for (const link of document.querySelectorAll("a")) {
  link.addEventListener("click", () => video.pause());
}
for (const [index, episode] of course.entries()) {
  const tab = append(nav, "button", episode === guided ? original.title : episode.title);
  tab.addEventListener("click", () => {
    recalled = false;
    jump(course[index], course[index].chapters[0]);
    renderDirectory();
  });
}
for (const [button, edition] of [["guided", guided], ["original", original]]) {
  byId(button).addEventListener("click", () => {
    if (edition === currentEpisode) return;
    course[6] = edition;
    const chapter = edition.chapters.find(c => c.title === currentChapter.title)
      ?? edition.chapters.find(c => c.core === currentChapter.core && c.steps.some(s => s.page === currentStep.page));
    jump(edition, chapter ?? edition.chapters[0]);
  });
}
function resume() {
  if (narrow.matches) video.scrollIntoView({block: "nearest"});
  video.play().catch(() => {});
}
byId("continue").addEventListener("click", resume);
practice.addEventListener("change", () => {
  if (!practice.checked && !quiz.hidden) resume();
  else sync(video.currentTime);
});
video.addEventListener("play", () => {
  quiz.hidden = true;
  if (pendingSeek === null) sync(video.currentTime);
});
video.addEventListener("loadedmetadata", () => {
  if (pendingSeek !== null) {
    video.currentTime = pendingSeek;
    pendingSeek = null;
  }
});
for (const event of ["timeupdate", "seeked", "ratechange"]) {
  video.addEventListener(event, () => {
    if (pendingSeek === null) sync(video.currentTime);
  });
}
video.addEventListener("error", () => {
  byId("error").textContent = "无法播放视频，请检查本地文件 " + currentEpisode.src;
  byId("error").hidden = false;
});
for (const [button, direction] of [["prev", -1], ["next", 1]]) {
  byId(button).addEventListener("click", () => {
    const steps = currentChapter.steps;
    const step = steps[steps.indexOf(currentStep) + direction];
    if (step) seek(step.at);
  });
}
byId("stepTitle").addEventListener("change", e => seek(Number(e.target.value)));
for (const id of ["all", "recalled"]) {
  byId(id).addEventListener("click", () => {
    search.value = "";
    recalled = id === "recalled";
    renderDirectory();
  });
}
search.addEventListener("input", () => {
  recalled = false;
  renderDirectory();
});
search.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.isComposing) directory.querySelector("button")?.click();
});
const initial = course[practiceEntry ? 6 : 0];
jump(initial, initial.chapters[0]);
</script>
</body>
</html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", type=Path)
    print(build(pdf=parser.parse_args().pdf).resolve())
