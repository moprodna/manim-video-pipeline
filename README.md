# Manim Video Pipeline（2026 改良版硬核科普视频自动化流水线）

面向数学、算法与理工科高密度可视化教学视频的 **Spec 驱动 + SymPy 真值校验 + 声画原生同步 + 视觉自动质检 + 双轨合成** 全自动工程脚手架。

## 核心工作流架构

```text
specs/<ep>.yaml (单一事实源)
   ├──▶ 1. mvp verify   : SymPy 符号真值验算 + LaTeX 常见笔误静态审计
   ├──▶ 2. mvp tts      : 数学口语发音预处理 + Edge-TTS（含 Windows 离线降级）→ durations.json
   ├──▶ 3. mvp render   : ManimCE 按真实语音时长反向驱动 run_time + 消化留白 → timeline.json
   ├──▶ 4. mvp qa       : 自动抽帧 + 安全区/字幕遮挡硬检 + Contact Sheet 审片总览图
   └──▶ 5. mvp compose  : 帧级音频对轨 + -14 LUFS 响度标准化 + 双轨硬字幕（主字幕+顶部注释）+ B 站章节表
```

## 快速上手

```powershell
# 1. 安装隔离依赖（首次执行）
uv sync

# 2. 环境自检（自动配置内置 FFmpeg 并检查 MiKTeX / ManimCE）
uv run mvp doctor

# 3. 一键跑通自带的复变函数演示集（支持 --pacing fast|standard|slow 一键双速出片）
uv run mvp run specs/ep01_cauchy_demo.yaml -q l --pacing standard

# 4. 脚手架新建你自己的新分集
uv run mvp new-episode ep02_laurent --title "直观理解泰勒展式与洛朗展式"
```

## 目录结构

- `core/theme.py`：三代演进视觉主题预设（`classic_2024` / `blueprint_2025` / `slate_2026`）、Z-Index 分层、三层景深复平面网格、半透明公式卡、纯 Manim 霓虹辉光文字、精密尺寸标注、极简离散柱状图
- `core/math_viz.py`：对数压缩向量场、抽帧切/法向采样器、散度/旋度微元、CSG 布尔割线拓扑手术组件
- `core/synced_scene.py`：音画原生同步基类 `SyncedMathScene`
- `pipeline/`：环境自举、SymPy 校验、TTS 与双轨字幕引擎、视觉自检、FFmpeg 合成器与 CLI 总控
- `prompts/`：适配 2026 三角色 AI 协作（架构师 / 编码员 / 多模态审片员）的标准提示词模板
- `specs/` & `scenes/`：按分集模块化的 YAML 分镜契约与 ManimCE 场景代码
- `build/<episode_id>/`：每集完整产物（数学验算报告、分段配音、审片图、纯净母版、双轨硬字幕成片与 B 站章节表）

## 效果预览（自动审片 Contact Sheet）

![审片总览图](docs/contact_sheet.png)
