# Manim Video Pipeline v0.4（教学设计引擎 + 课程工厂自动化视频流水线）

不仅解决“把讲稿做成高同步动画”，更把**零基础认知铺垫、防视觉疲劳多布局、一算一理原理闭环与母题迁移自测**固化为工程级底座的全自动教学视频生产系统。

## 核心工作流架构

```text
specs/<ep>.yaml (教学+数学单一事实源)   [可选: 6布局板书 → mvp boards (Playwright 1080p)]
   ├──▶ 1. mvp verify         : SymPy 数学真值 + LaTeX 审计 + v0.4 教学设计结构审计（5幕弧/防疲劳/原理覆盖）
   ├──▶ 2. mvp tts            : 并发哈希缓存 TTS（Edge / HTTP API / 本地录音 / SAPI）+ WordBoundary 词级时间戳
   ├──▶ 3. mvp render         : SingleStreamWriter 单流并行 NVENC 渲染 + 整帧对齐 + Mobject 几何碰撞 QA
   ├──▶ 4. mvp qa             : 几何碰撞 + 像素安全区硬检 + 安全区标尺 Contact Sheet
   └──▶ 5. mvp compose        : 零损拼母版 + 两遍 -14 LUFS + 内嵌 MP4 章节 + NVENC 双轨字幕 + 终审图
             │
             ├──▶ mvp bundle course.yaml      : 精选分集/场景打包带内嵌章节的合集连播视频
             └──▶ mvp build-site course.yaml  : 离线交互学习站（思考点自动暂停 + 三层渐进自测 + 3秒决策速查卡）
```

## v0.4 教学设计引擎亮点

- **教学结构审计器 (`mvp audit-pedagogy` / `mvp verify --strict-pedagogy`)**：自动核查 5 幕教学弧（`hook` / `identify` / `walkthrough` / `checkpoint` / `transfer`）、连续同布局防疲劳、连续纯算术推导跳跃、核心术语首现铺垫与自测元数据，输出 0–100 教学健康分。
- **6 种语义化防疲劳板书布局**：`split_board`、`hero_intuition`、`decision_tree`、`focus_zoom`、`pause_challenge`（自动叠加 Manim 实时倒计时进度条）、`transfer_matrix`（母题 vs 变式双栏对照），样板见 `specs/templates/v04_boards_showcase.yaml`。
- **原生 Manim 教学视觉组件 (`core/pedagogy_ui.py`)**：`make_invariant_banner`（金边原理卡）、`make_misconception_card`（误区对照卡）、`make_decision_flow`（选法决策流）、`play_pause_challenge`（聚光灯倒计时思考卡）。
- **学练迁移闭环网页站 (`mvp build-site`)**：新增「思考点自动暂停」开关、三层渐进式自测揭晓（① 识别特征 → ② 起手提示 → ③ 完整解答）、专题 3 秒决策速查抽屉与本步原理随播提示条。

## 快速上手

```powershell
# 1. 安装依赖并自检环境（NVENC / MiKTeX / FFmpeg / Node）
uv sync --dev
uv run mvp doctor

# 2. 检验 v0.4 教学样板（数学真值 + 教学健康分）
uv run mvp verify specs/templates/v04_pedagogy_blueprint.yaml --strict-pedagogy

# 3. 一键并行硬编全链路出片
uv run mvp run specs/ep01_cauchy_demo.yaml -q l --workers 2 --encoder auto

# 4. 预览全部 6 种防视觉疲劳 HTML 板书布局（需已安装 playwright）
uv run mvp boards specs/templates/v04_boards_showcase.yaml

# 5. 运行全套回归测试
uv run pytest -v
```

## 效果预览（自动审片 Contact Sheet）

![审片总览图](docs/contact_sheet.png)
