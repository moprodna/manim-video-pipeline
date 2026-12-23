// 通用 v0.4 多布局（6 种教学板书模式）1920x1080 Playwright 渲染器，输出 PNG 底板与精确 DOM layout.json。
import fs from "node:fs";
import path from "node:path";

async function loadPlaywright() {
  try {
    return await import("playwright");
  } catch {
    throw new Error(
      "未找到 Node 模块 `playwright`。请先在项目目录或全局安装：`npm install playwright`"
    );
  }
}

function layoutInPage(data) {
  const one = (sel) => document.querySelector(sel);
  const all = (sel) => Array.from(document.querySelectorAll(sel));
  const box = (el) => {
    if (!el) return [0, 0, 0, 0];
    const r = el.getBoundingClientRect();
    return [r.left, r.top, r.width, r.height].map(Math.round);
  };
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");

  const mode = data.layout || "split_board";
  document.body.dataset.layout = mode;

  const title = one("h1");
  const diagram = one(".board");
  const proof = one("#proof");
  const tagline = one(".hero-tagline");
  const stageBadge = one(".stage-pill");

  title.textContent = data.title || "";
  title.style.fontSize = "";
  one("#topic").textContent = data.topic || "";
  one("#chapter").textContent = data.chapter || "";
  stageBadge.textContent = data.stage_label || "";

  while (title.scrollWidth > title.clientWidth && parseFloat(getComputedStyle(title).fontSize) > 32) {
    title.style.fontSize = (parseFloat(getComputedStyle(title).fontSize) - 1) + "px";
  }

  // 按 6 种布局动态填充主舞台内容
  tagline.textContent = data.tagline || "";
  if (mode === "decision_tree") {
    const branches = Array.isArray(data.branches) ? data.branches : [];
    diagram.innerHTML =
      '<div class="decision-grid">' +
      branches
        .map(
          (b) =>
            `<div class="decision-card">` +
            `<div class="cond">${esc(b.condition)}</div>` +
            `<div class="act">${esc(b.action)}</div>` +
            (b.pitfall ? `<div class="pit">避坑：${esc(b.pitfall)}</div>` : "") +
            `</div>`
        )
        .join("") +
      "</div>";
  } else if (mode === "pause_challenge") {
    const opts = Array.isArray(data.options) ? data.options : [];
    diagram.innerHTML =
      `<div class="challenge-panel">` +
      `<div class="challenge-badge">${esc(data.badge || "暂停思考 · 先自己判断")}</div>` +
      `<div class="challenge-question">${esc(data.question || data.title)}</div>` +
      (opts.length
        ? `<div class="challenge-options">${opts.map((o) => `<div class="challenge-opt">${esc(o)}</div>`).join("")}</div>`
        : "") +
      `<div id="countdownSlot"></div>` +
      `</div>`;
  } else if (mode === "transfer_matrix") {
    diagram.innerHTML =
      `<div class="transfer-bar">` +
      `<div class="transfer-pill changed">变了的壳：${esc(data.changed || "背景、数字或边界条件")}</div>` +
      `<div class="transfer-pill invariant">不变的核：${esc(data.invariant || "核心判断标准与算法结构")}</div>` +
      `</div>` +
      `<div class="transfer-cols">` +
      `<div class="transfer-col"><h2>${esc(data.left_title || "母题原型")}</h2><div class="col-body">${data.left_html || ""}</div></div>` +
      `<div class="transfer-col variant"><h2>${esc(data.right_title || "陌生变式")}</h2><div class="col-body">${data.right_html || ""}</div></div>` +
      `</div>`;
  } else {
    diagram.innerHTML = data.board_html || "";
  }

  // 右侧原理与推导栏（split_board / focus_zoom 使用）
  one("#given").textContent = data.given || "";
  one("#hint").textContent = data.hint || "";

  const whyBox = one(".why-box");
  const misBox = one(".mis-box");
  if (data.why) {
    whyBox.classList.add("active");
    whyBox.querySelector(".v").textContent = data.why;
  } else {
    whyBox.classList.remove("active");
  }
  if (data.misconception) {
    misBox.classList.add("active");
    misBox.querySelector(".v").textContent = data.misconception;
  } else {
    misBox.classList.remove("active");
  }

  const eq = one("#eq");
  eq.replaceChildren();
  const eqLines = Array.isArray(data.eq) ? data.eq : data.eq ? [String(data.eq)] : [];
  eq.style.display = eqLines.length ? "" : "none";
  for (const line of eqLines) {
    const div = document.createElement("div");
    div.textContent = line;
    eq.append(div);
  }
  eq.style.fontSize = "";
  if (eqLines.length && eq.clientWidth > 0) {
    const widest = Math.max(...all("#eq div").map((el) => el.offsetWidth), 0);
    if (widest > eq.clientWidth && widest > 0) {
      eq.style.fontSize = Math.floor(38 * (eq.clientWidth / widest)) + "px";
    }
  }

  // 自适应缩放（仅对需要缩放入框的布局缩放）
  proof.style.transform = "";
  diagram.style.transform = "";
  let scale = 1;
  let zoom = 1;
  if (mode === "split_board" || mode === "focus_zoom" || mode === "hero_intuition") {
    const maxW = mode === "hero_intuition" ? 1480 : mode === "focus_zoom" ? 920 : 1100;
    const maxH = mode === "hero_intuition" ? 560 : 680;
    diagram.style.width = `${maxW}px`;
    scale = Math.min(1, maxW / Math.max(1, diagram.scrollWidth), maxH / Math.max(1, diagram.scrollHeight));
    diagram.style.transform = `scale(${scale})`;
    if (mode !== "hero_intuition") {
      zoom = Math.min(1, 680 / Math.max(1, proof.offsetHeight));
      proof.style.transform = `scale(${zoom})`;
    }
  } else {
    diagram.style.width = "100%";
  }

  const bad = all("th,td,.datum,#eq,header,h1").filter((el) => el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 3);
  const overflow = bad.map((el) => (el.className || el.tagName) + "/" + el.innerText.slice(0, 18));

  const target = [];
  const selectors = data.target_selectors?.length
    ? data.target_selectors
    : [".pivot", "td.focus", "td.hot", "td.good", ".winner", "[data-focus]"];
  for (const sel of selectors) {
    const found = all(sel);
    if (found.length && found.length <= 10) {
      target.push(...found.map(box));
      break;
    }
  }

  const ordered = all(".ord").sort((a, b) => Number(a.textContent) - Number(b.textContent));
  const route = ordered.map((el) => box(el.closest("td") || el));
  const countdown = mode === "pause_challenge" ? box(one("#countdownSlot")) : [0, 0, 0, 0];

  return {
    layout: mode,
    eq: eqLines.length && (mode === "split_board" || mode === "focus_zoom") ? box(eq) : [0, 0, 0, 0],
    hint: data.hint && (mode === "split_board" || mode === "focus_zoom") ? box(one("#hint")) : [0, 0, 0, 0],
    countdown,
    target,
    route,
    arcs: [],
    overflow,
    diagram: box(diagram),
    proof: box(proof),
    scale: Number(scale.toFixed(3)),
    zoom: Number(zoom.toFixed(3)),
  };
}

async function main() {
  const payloadFile = process.argv[2];
  if (!payloadFile) throw new Error("用法: node board_runner.mjs <payload.json>");
  const job = JSON.parse(fs.readFileSync(payloadFile, "utf8"));
  const outDir = job.output_dir;
  fs.mkdirSync(outDir, { recursive: true });
  const css = fs.readFileSync(job.css_path, "utf8");

  const { chromium } = await loadPlaywright();
  let browser;
  for (const launchOpts of [{ channel: "chrome", headless: true }, { channel: "msedge", headless: true }, { headless: true }]) {
    try {
      browser = await chromium.launch(launchOpts);
      break;
    } catch {
      continue;
    }
  }
  if (!browser) {
    throw new Error("无法启动 Chromium / Chrome / Edge，请确认已安装浏览器或运行 `npx playwright install chromium`。");
  }

  const metrics = {};
  const layoutPath = path.join(outDir, "layout.json");
  if (job.only_keys?.length && fs.existsSync(layoutPath)) {
    Object.assign(metrics, JSON.parse(fs.readFileSync(layoutPath, "utf8")));
  }

  try {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, reducedMotion: "reduce" });
    await page.setContent(
      '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><style>' +
        css +
        '</style><body data-layout="split_board">' +
        '<header><h1></h1><div class="crumb"><span class="stage-pill"></span><span id="topic"></span><i>/</i><b id="chapter"></b></div></header>' +
        '<main><section><div class="board"></div></section>' +
        '<div class="hero-tagline"></div>' +
        '<aside><div id="proof"><div id="given"></div>' +
        '<div class="why-box"><div class="k">为什么成立（底层不变式）</div><div class="v"></div></div>' +
        '<div class="mis-box"><div class="k">常见误解提醒</div><div class="v"></div></div>' +
        '<div id="eq"></div><div id="hint"></div></div></aside></main></body></html>'
    );

    const overflows = [];
    for (const item of job.boards) {
      if (job.only_keys?.length && !job.only_keys.includes(item.key)) continue;
      const metric = await page.evaluate(layoutInPage, item);
      metrics[item.key] = metric;
      if (metric.overflow.length) overflows.push({ key: item.key, overflow: metric.overflow });
      await page.screenshot({ path: path.join(outDir, `${item.key}.png`) });
    }
    fs.writeFileSync(layoutPath, JSON.stringify(metrics, null, 2), "utf8");
    console.log(JSON.stringify({ rendered: Object.keys(metrics).length, overflows }));
  } finally {
    await browser.close();
  }
}

main().catch((err) => {
  console.error(err.stack || String(err));
  process.exitCode = 1;
});
