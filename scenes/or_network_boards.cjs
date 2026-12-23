// Render one fixed-coordinate graph per example so the eye can follow changes between steps.
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const runtime = path.join(os.homedir(), ".cache", "codex-runtimes", "codex-primary-runtime", "dependencies", "node");
const {chromium} = require(require.resolve("playwright", {paths: [__dirname, runtime]}));

function render(data) {
  const canvas = document.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  const bg = "#1B1C1F", ink = "#F2F5F5", muted = "#AAB9C7", rule = "#425260";
  const gold = "#FFD486", mint = "#81E6C9", orange = "#FF9976", blue = "#86CCFF";
  const model = data.model;
  const focus = data.focus?.split(" ") ?? [];
  const exam = model === "exam", tree = model === "tree", cut = data.view === "cut";
  const target = [];
  const paths = {};
  const spots = {
    lead: {rect: [1225,401,630,86]},
    eq: {rect: [1225,493,630,98]},
    hint: {rect: [1225,643,630,130]},
  };

  function box(x,y,w,h,fill,r=0,border=null) {
    ctx.beginPath();
    ctx.roundRect(x,y,w,h,r);
    ctx.fillStyle=fill;
    ctx.fill();
    if (border) {
      ctx.lineWidth=2;
      ctx.strokeStyle=border;
      ctx.stroke();
    }
  }
  function label(text,x,y,size,color=ink,bold=false,align="center",width=Infinity) {
    ctx.textAlign=align;
    ctx.textBaseline="middle";
    ctx.fillStyle=color;
    function measure() {
      ctx.font=(bold ? "bold " : "")+size+'px "Microsoft YaHei UI", "Microsoft YaHei", sans-serif';
      return ctx.measureText(text).width;
    }
    while (measure()>width) size--;
    if (size<28) throw Error(data.title+" / "+text+" too small: "+size);
    ctx.fillText(text,x,y);
  }
  function line(a,b,color=rule,width=2,dash=[]) {
    ctx.beginPath();
    ctx.moveTo(...a);
    ctx.lineTo(...b);
    ctx.setLineDash(dash);
    ctx.lineWidth=width;
    ctx.strokeStyle=color;
    ctx.stroke();
    ctx.setLineDash([]);
  }
  function arrow(a,b,color,thick=false,dashed=false,offset=0,directed=true) {
    const angle=Math.atan2(b[1]-a[1],b[0]-a[0]);
    const dx=Math.cos(angle), dy=Math.sin(angle);
    const gap=Math.sqrt(39**2 - offset**2)+4;
    const start=[a[0]+gap*dx-offset*dy,a[1]+gap*dy+offset*dx];
    const end=[b[0]-gap*dx-offset*dy,b[1]-gap*dy+offset*dx];
    const tip=thick ? 25 : 21;
    const stop=directed ? [end[0]-(tip-4)*dx,end[1]-(tip-4)*dy] : end;
    line(start,stop,color,thick ? 8 : 4,dashed ? [17,9] : []);
    if (directed) {
      ctx.save();
      ctx.translate(...end);
      ctx.rotate(angle);
      ctx.fillStyle=color;
      ctx.beginPath();
      ctx.moveTo(0,0);
      ctx.lineTo(-tip,-tip*.49);
      ctx.lineTo(-tip,tip*.49);
      ctx.fill();
      ctx.restore();
    }
    return [start,stop];
  }

  function heading() {
    box(0,0,1920,1080,bg);
    label(data.title,80,157,59,ink,true,"left",1150);
    label("图与网络   /   "+data.chapter,1840,163,33,muted,false,"right",595);
    line([80,220],[1840,220]);
    line([1178,275],[1178,892]);
    const caption=data.quiz ? "先自己算一遍" : data.flow ? "看流量变化" : "看累计距离";
    const accent=data.quiz ? gold : blue;
    box(1236,322,6,34,accent,3);
    label(caption,1260,341,32,accent,true,"left",565);
    const lines=data.lines.map(text=>text.replace(/，(?=\s*\d+[^()]*\))/g,", "));
    label(lines[0],1236,446,42,ink,false,"left",605);
    label(lines[1],1236,542,42,ink,false,"left",605);
    line([1236,621],[1838,621]);
    label(lines[2],1236,708,51,gold,true,"left",605);
  }

  function capacity() {
    label("仓库  s",200,430,40,ink,true);
    label("1 号站",1012,430,40,ink,true);
    line([310,430],[881,430],mint,6);
    label("▶",886,430,35,mint);
    label("8 (7)",598,330,68,gold,true);
    for (let i=0;i<8;i++) {
      const x=163+115*i;
      box(x,510,96,106,i<7 ? "#20584D" : "#302D26",11,i<7 ? mint : gold);
      label(i<7 ? String(i+1) : "空",x+48,565,42,i<7 ? mint : gold,true);
    }
    line([163,652],[949,652],mint,3);
    label("已安排 7 箱",556,709,38,mint,true);
    label("剩 1",1016,709,36,gold,true);
    spots.empty = {rect: [961,502,112,122], highlight: true, visible: true};
  }

  function balance() {
    const first=data.view.startsWith("swap2"), ask=data.view==="swap2ask";
    const count=first ? 9 : 5, old=first ? 5 : 4;
    const cell=first ? 94 : 144;
    const x0=first ? 253 : 294;
    const provider=first ? "仓库" : "1 号", other=first ? "1 号" : "4 号";
    label((first ? "2 号站" : "3 号站")+"每天收到 "+count+" 箱",606,320,44,ink,true);
    for (const i of [0,1]) {
      const n=old+i, y=410+i*200;
      label(i ? "调整后" : "原计划",156,y+43,34,muted,true);
      for(let j=0;j<count;j++) {
        const blank=ask && i && j>=n;
        const color=blank ? rule : j<n ? mint : orange;
        const fill=blank ? "#23292F" : j<n ? "#1D534B" : "#613B31";
        box(x0+j*cell,y,cell-11,86,fill,9,color);
        if(!blank) label(j<n ? provider : other,x0+j*cell+(cell-11)/2,y+44,29,color,true);
      }
      label(provider+"送 "+n+" 箱",x0+16,y+128,32,mint,true,"left");
      label(other+"送 "+(ask && i ? "?" : count-n)+" 箱",x0+cell*count-26,y+128,32,orange,true,"right");
    }
    if (!ask) {
      // Show the same box in both rows until the speaker changes its supplier.
      const left = x0+old*cell-5;
      spots.cell = {rect: [left,604,cell-1,98], from: [left,404], highlight: true};
      spots.row = {rect: [83,592,1034,184]};
      spots.more = {rect: [x0,711,315,55]};
      spots.less = {rect: [x0+cell*count-339,711,330,55]};
      spots.caption = {rect: [274,822,695,76]};
    }
    label(ask ? "合计仍然是 9 箱" : "金框里的这一箱，换了供货人",621,860,34,gold,true);
  }

  function floorplan() {
    if (data.flow && !exam) return {
      points:{s:[155,538],1:[435,344],2:[435,731],3:[794,344],4:[794,731],t:[1074,538]},
      labels:{s1:[257,392],s2:[257,685],12:[352,538],13:[617,286],32:[557,496],
              24:[cut?558:617,786],43:[877,538],"3t":[984,393],"4t":[995,684]}};
    if (exam) return {
      points:{s:[150,536],1:[496,536],2:[721,327],3:[721,745],t:[1083,536]},
      labels:{s2:[405,374],s1:[405,580],s3:[403,704],21:[644,509],13:[644,583],
              23:[800,534],"2t":[954,393],"3t":[955,689]}};
    if (model==="negative") return {
      points:{s:[191,716],1:[1034,716],2:[612,339]},
      labels:{s1:[612,768],s2:[369,465],21:[864,462]}};
    if (tree) return {
      points:{1:[149,502],2:[443,303],3:[443,502],4:[443,701],
              5:[793,303],6:[793,502],7:[793,701],8:[1087,502]},
      labels:{12:[260,371],13:[293,467],14:[261,637],23:[399,402],25:[618,269],
              34:[399,600],35:[572,377],36:[622,470],37:[566,618],47:[619,739],
              56:[838,405],58:[962,366],67:[838,603],68:[943,464],78:[966,642]}};
    return {
      points:{1:[149,502],2:[443,303],3:[443,502],4:[443,701],
              5:[793,303],6:[793,701],7:[1087,502]},
      labels:{12:[261,367],13:[293,467],14:[261,636],32:[399,401],34:[393,600],
              43:[496,600],36:[585,642],46:[616,740],62:[666,493],65:[837,500],
              25:[618,268],57:[966,367],67:[966,641]}};
  }

  function boundary() {
    const a=exam ? [279,263] : [987,261], b=exam ? [279,820] : [614,822];
    ctx.beginPath();
    ctx.moveTo(80,a[1]);
    ctx.lineTo(...a);
    ctx.lineTo(...b);
    ctx.lineTo(80,b[1]);
    ctx.fillStyle="#182E3C";
    ctx.fill();
    line(a,b,gold,4,[12,9]);
  }

  function drawGraph() {
    const {points,labels}=floorplan();
    if(cut) boundary();
    const treeView=data.view==="tree";
    const inTree=new Set();
    if(treeView) {
      for(const path of Object.values(data.paths)) {
        if(path.length>1) inTree.add(path.slice(-2));
      }
    }
    const lights=new Set(focus.join(""));
    const colors={};
    for (const id of Object.keys(data.edges)) {
      const reverse=id[1]+id[0];
      const back=!!data.flow && focus.includes(reverse);
      const lit=focus.includes(id) || (tree && focus.includes(reverse));
      const used=treeView && (inTree.has(id)||inTree.has(reverse));
      const split=!tree && data.edges[reverse]!==undefined;
      if (treeView && !used) continue;
      const color=lit ? (cut ? gold : mint) : used ? blue : (!focus.length ? "#A2B4C6":"#617788");
      const [a,b]=[points[id[0]],points[id[1]]];
      const ends=arrow(a,b,color,lit,false,split ? 14 : 0,!tree);
      paths["a_"+id]=ends;
      if(tree) paths["a_"+reverse]=[ends[1],ends[0]];
      if(back) {
        paths["a_"+reverse]=arrow(b,a,orange,true,true,23);
      }
      colors[id]=back ? orange : lit ? color : data.edges[id]<0 ? orange : !focus.length || used ? ink : "#A6B4C2";
    }
    for (const arc of focus) {
      if (!paths["a_"+arc]) throw Error(data.title+" / arc "+arc);
      paths["r_"+arc]=[...paths["a_"+arc]].reverse();
    }
    for (const [id,color] of Object.entries(colors)) {
      const [x,y]=labels[id];
      const value=data.flow ? data.edges[id]+"("+data.flow[id]+")" : String(data.edges[id]).replace("-","−");
      label(value,x,y,data.flow ? 36 : 34,color,true);
      if (data.flow) {
        const w = data.edges[id] >= 10 ? 136 : 106;
        spots["f_"+id] = {rect: [x-w/2,y-28,w,56], previous: true, highlight: true};
      }
    }
    const marks=Object.fromEntries((data.marks?.split(" ")??[]).map(s=>[s[0],s.slice(1)]));
    for(const [id,[x,y]] of Object.entries(points)) {
      const fixed=data.fixed?.includes(id);
      const active=lights.has(id);
      let color=active ? mint : fixed ? blue : "#99AFC2";
      if(cut) color=data.side.includes(id) ? blue : gold;
      const fill=color===mint ? "#18483F" : color===gold ? "#483C2C" : color===blue ? "#204461" : "#263340";
      box(x-37,y-37,74,74,fill,37,color);
      label(id,x,y-1,40,ink,true);
      if (marks[id]) {
        const cy=y+(y>600 ? 56 : -57);
        const cx=id==="s" ? x-42 : x+45;
        box(cx-31,cy-24,62,48,"#493D29",12);
        label(marks[id],cx,cy,34,gold,true);
        spots["m_"+id] = {rect: [cx-32,cy-25,64,50]};
      }
    }
    if (data.flow) {
      let legend="括号外是容量，括号内是当前流量";
      if (data.marks) legend="点旁的金色数字表示沿路还能多送几箱";
      if (cut) legend="蓝色一侧可以从 s 到达";
      if(focus.some(arc=>!(arc in data.edges))) {
        label("绿色实线　增加流量",330,875,32,mint,true);
        label("橙色虚线　减少原流量",852,875,32,orange,true);
      } else label(legend,613,875,32,muted);
    } else if (data.dist) {
      distanceRow();
    } else {
      label("负权边　2 → 1　长度为 −5",613,870,34,orange,true);
    }
  }

  function distanceRow() {
    const ids=Object.keys(data.dist);
    const gap=889/ids.length;
    label("点号",165,807,29,muted,true);
    label("距离",165,867,29,muted,true);
    for(const [i,id] of ids.entries()) {
      const x=244+(i+.5)*gap;
      const done=data.fixed.includes(id);
      box(x-gap/2+4,781,gap-8,115,done?"#203B4F":"#2A2D33",10);
      label(id,x,808,31,done?blue:muted);
      label(String(data.dist[id]),x,864,40,done?blue:gold,true);
      spots["d_"+id] = {rect: [Math.round(x)-42,837,84,54], previous: true, highlight: true};
    }
    label("蓝色已确定　　　　金色暂定",650,921,28,muted);
  }

  function answers() {
    const xs=[160,581,1022];
    ["终点","从 1 号出发的最短路线","距离"].forEach((t,i)=>label(t,xs[i],301,34,blue,true));
    for (let id=2;id<=8;id++) {
      const y=381+(id-2)*78;
      line([94,y-39],[1110,y-39]);
      if(id===6) box(94,y-37,1016,74,"#1D403F",7);
      const row=[String(id),[...data.paths[id]].join(" → "),String(data.dist[id])];
      row.forEach((t,i)=>label(t,xs[i],y,38,id===6?mint:ink,true));
    }
    target.push([94,654,1016,77]);
  }

  heading();
  if (data.view==="capacity") capacity();
  else if (data.view?.startsWith("swap")) balance();
  else if (data.view==="answers") answers();
  else drawGraph();
  for (const name of Object.keys(data.sync)) {
    if (!spots[name] && !paths[name]) throw Error(data.title+" / missing cue "+name);
  }
  return {paths, spots, target};
}

async function main() {
  const root=process.argv[2];
  const dir=path.join(root,"boards");
  fs.mkdirSync(dir,{recursive:true});
  const boards=JSON.parse(fs.readFileSync(path.join(root,"boards.json"),"utf8"));
  const layout={};
  const browser=await chromium.launch({channel:"chrome",headless:true});
  try {
    const page=await browser.newPage({viewport:{width:1920,height:1080}});
    await page.setContent('<!doctype html><html lang="zh-CN"><body style="margin:0"><canvas width="1920" height="1080"></canvas></body></html>');
    for (const [key,data] of Object.entries(boards)) {
      layout[key]=await page.evaluate(render,data);
      const png=await page.evaluate(()=>document.querySelector("canvas").toDataURL().split(",")[1]);
      fs.writeFileSync(path.join(dir,key+".png"),Buffer.from(png,"base64"));
    }
    fs.writeFileSync(path.join(dir,"layout.json"),JSON.stringify(layout));
    console.log("Rendered",Object.keys(layout).length,"boards");
  } finally {
    await browser.close();
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
