// Render the mathematical content of the local revision course as clean full-HD plates.
// Run with Node and Playwright installed, passing the original interactive lesson as argv[2].
const fs = require("node:fs");
const vm = require("node:vm");
const {chromium} = require("playwright");

const folder = "build/or_course";
const css = fs.readFileSync("specs/or_course/board.css","utf8");
const input = fs.readFileSync(process.argv[2],"utf8");
const start = input.indexOf("const $=id=>");
const end = input.indexOf("const shots=", start);
if (start < 0 || end < 0) throw Error("找不到互动复习课数据");
const {records, topics} = vm.runInNewContext(input.slice(start, end) + "\n;({records, topics})", {}, {timeout:5000});
if(records.length !== 39 || records.some((unit,i) => unit.id !== i)) throw Error("题型目录已变化");
fs.mkdirSync(folder + "/boards", {recursive:true});
fs.writeFileSync(folder + "/units.json",JSON.stringify(records));

function videoText(value) {
  return value.replace(/点新行任一格，逐项查看/g,"新行来自")
    .replace(/，点任一数看计算。/g,"。")
    .replace(/点行差、列差看两个最小运价/g,"差额取两个最低运价之差")
    .replace(/点任一候选格，核对/g,"每格都要计入")
    .replace(/点(?:弧上|下一张|矩阵|各格|表内|表中|新表|最[后]|图中|结点|数字|已检|任意|任一|格子|击)[^。<]*。/g,"")
    .replace(/想逐格练分配[^。]*。/g,"虚拟销地的分配量就是各产地的剩余量。")
    .replace(/想分步练习[^。]*。/g,"沿回路交替加减同一个量，保持各行、各列的和。")
    .replace(/在同题切换[^。]*。|用上面的「同题切换」[^。]*。/g,"可以用位势法或闭回路法复核各个空格的检验数。")
    .replace(/>8\/2</g,">4<").replace(/>−32\/2</g,">−16<")
    .replace("红弧","橙色弧").replace("浅绿为零元素","绿色表示零元素");
}

function pageData(u, i) {
  const a = u.steps[i];
  const topic = topics[u.num-1];
  const board = videoText(a.board);
  let given = videoText(i === 0 && (u.id < 20 || [22,32,34,37].includes(u.id)) ? u.brief : a.body);
  let hint = videoText(a.tip);
  if(u.id === 9 && i === 4) hint = "⑥ 的上界为 209/7。目标值必为整数，取整后上界为 29，已有值 29，求最优值时可提前剪枝。";
  if(u.id === 31 && i === 5) {
    given = "取 x₁ = 2，第二条约束给出 x₂ ≤ 25/7。课件保留分数上界，继续画出下一层。";
    hint = "要列出全部最优解时，上界等于已有最优值的分枝仍可能给出并列解。";
  }
  if(u.id === 11 && i === 1) hint = "每种方案都恰好从这一行取一个数，同减一个常数不会改变各方案的优劣。";
  if(u.id === 17 && i === 0) hint = "弧上 8(7) 表示容量为 8，当前流量为 7，正向还可增加 1。";
  if(u.id === 13 && i === 0) hint = "允许亏损的格子照常换算。禁派格用大成本 M 标记，最后复核是否满足限制。";
  if(u.id === 22 && i === 0) given = a.body;
  if(i === 0 && u.id === 35) given = "给定可用设备数 s，从 0 到 s 枚举本厂分配量，查表加上下一个厂能获得的最大利润。";
  const caption = (topic.mainIds.includes(u.id) ? "母题" : "分支") + " · " + u.name;
  return {title:a.title, board, given, hint, caption, field:topic.name,
          eq:a.eq.split("<br>"), key:[u.id,i].map(x=>String(x).padStart(2,"0")).join("_")};
}

function layout(data) {
  const one = sel => document.querySelector(sel);
  const all = sel => Array.from(document.querySelectorAll(sel));
  const box = el => {
    const r = el.getBoundingClientRect();
    return [r.left,r.top,r.width,r.height].map(Math.round);
  };
  const title=one("h1"), diagram=one(".board"), proof=one("#proof");
  title.textContent = data.title;
  title.style.fontSize="";
  one("#topic").textContent=data.field;
  one("#chapter").textContent=data.caption;
  while(title.scrollWidth > title.clientWidth && parseFloat(getComputedStyle(title).fontSize)>40)
    title.style.fontSize=(parseFloat(getComputedStyle(title).fontSize)-1)+"px";
  diagram.innerHTML=data.board;
  one("#given").textContent=data.given;
  one("#hint").textContent=data.hint;
  const eq=one("#eq");
  eq.replaceChildren();
  for (const line of data.eq) {
    const el=document.createElement("div");
    el.textContent=line;
    eq.append(el);
  }
  eq.style.fontSize="";
  const widest=Math.max(...all("#eq div").map(el=>el.offsetWidth));
  if(widest>eq.clientWidth) eq.style.fontSize=Math.floor(48*eq.clientWidth/widest)+"px";
  proof.style.transform = "";
  diagram.style.transform = "";
  diagram.style.width="1100px";
  // Buttons in the web course carry notes as attributes. Use their actual labels to size the cells.
  for (const scroll of all(".scroll")) {
    if (scroll.scrollWidth>scroll.clientWidth+1) {
      const ratio=scroll.scrollWidth/scroll.clientWidth;
      diagram.style.width=Math.ceil(diagram.offsetWidth*ratio+3)+"px";
    }
  }
  const scale=Math.min(1,1100/diagram.scrollWidth,620/diagram.offsetHeight);
  diagram.style.transform="scale("+scale+")";
  const zoom=Math.min(1,608/proof.offsetHeight);
  proof.style.transform="scale("+zoom+")";
  const bad=all("th,td,.datum,.scroll,#eq,header,h1").filter(el=>el.scrollWidth>el.clientWidth+3);
  const overflow=bad.map(el=>el.className+"/"+el.innerText.slice(0,18));
  const eqBox=box(eq);
  const hintBox=box(one("#hint"));
  const target=[];
  const ordered=all(".ord").sort((a,b)=>Number(a.textContent)-Number(b.textContent));
  const route=ordered.map(el=>box(el.closest("td")));
  const arcs=all(".arc.chosen .edge,.arc.backwards .edge,.arc.divide .edge").map(el=>{
    const pts=[el.getPointAtLength(0),el.getPointAtLength(el.getTotalLength())].map(p=>{
      const pos=p.matrixTransform(el.getScreenCTM());
      return [Math.round(pos.x),Math.round(pos.y)];
    });
    if(el.closest(".backwards")) pts.reverse();
    return pts;
  });
  for (const sel of [".pivot",".freight .hot:has(.datum)",".currentNode","td.circled",
                    "td.focus","td.hot","td.good",".winner",".redDot"]) {
    const found=all(sel);
    if(found.length && found.length<=10) {
      target.push(...found.map(box));
      break;
    }
  }
  return {eq:eqBox, hint:hintBox, target, route, arcs, overflow, diagram:box(diagram),
          proof:box(proof), font:parseFloat(getComputedStyle(eq).fontSize)*zoom, scale, zoom};
}

async function main() {
  const browser=await chromium.launch({channel:"chrome",headless:true});
  try {
    const page=await browser.newPage({viewport:{width:1920,height:1080}, reducedMotion:"reduce"});
    await page.setContent('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><style>'+css+
        '</style><header><h1></h1><div><span id="topic"></span><i>/</i><b id="chapter"></b></div></header>'+
        '<main><section><div class="board"></div></section><aside><div id="proof"><div id="given"></div>'+
        '<div id="eq"></div><div id="hint"></div></div></aside></main></html>');
    const captures=process.argv.slice(3);
    const metrics={};
    const output=folder+"/boards/layout.json";
    if(captures.length && fs.existsSync(output)) Object.assign(metrics,JSON.parse(fs.readFileSync(output,"utf8")));
    for(const u of records) {
      for(let i=0;i<u.steps.length;i++) {
        const data=pageData(u,i);
        if(captures.length && !captures.some(prefix=>data.key.startsWith(prefix))) continue;
        const size=await page.evaluate(layout,data);
        metrics[data.key]=size;
        if(size.overflow.length || size.scale<.75 || size.font<28) console.log(data.key,size.overflow,size.scale,size.font);
        await page.screenshot({path:folder+"/boards/"+data.key+".png"});
      }
    }
    fs.writeFileSync(output,JSON.stringify(metrics));
    console.log("Boards:",Object.keys(metrics).length);
  } finally {
    await browser.close();
  }
}
main().catch(err=>{console.error(err);process.exitCode=1});
