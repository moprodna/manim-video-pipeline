---
name: manim-video-pipeline
description: 用 mvp 流水线制作 Manim 中文教学视频，包括编写分镜 spec、配音、渲染、质检、合成、合集和课程网页。当用户要求制作数学/运筹学讲解视频、把讲稿或例题做成动画、新增一集或重渲某集时使用。不用于普通视频剪辑。
---

# Manim 教学视频流水线

`mvp` 负责校验、配音、渲染和合成；你负责写分镜 spec 与场景代码，并核对每一步的产物。

## 定位仓库

spec、场景和产物都在流水线仓库里，与当前目录无关。按顺序确定仓库根目录 `$repo`：

1. 环境变量 `MVP_HOME`；
2. 本 skill 的真实目录向上三级（全局安装通常是目录链接，要先解析链接）；
3. 都不成立就问用户，不要全盘搜索。

`$repo` 下应有 `pyproject.toml` 和 `pipeline/cli.py`。之后统一这样调用，spec 一律用绝对路径：

```powershell
$repo = if ($env:MVP_HOME) { $env:MVP_HOME } else {
  $dir = Get-Item '<本 skill 目录>'
  $real = if ($dir.Target) { @($dir.Target)[0] } else { $dir.FullName }
  (Resolve-Path "$real\..\..\..").Path
}
uv run --project $repo mvp doctor
```

首次使用先跑 `doctor`。`latex` 或 `dvisvgm` 缺失时，公式无法渲染；`node` 只有 HTML 板书需要。

## 制作一集

1. **看工作区。** 跑 `git status`。已有的未提交改动属于别人，不要覆盖或顺手提交。
2. **建脚手架。** `mvp new-episode <id> --title "标题"`；以表格和逐步演算为主时加 `--mode hybrid`。
3. **写 spec。** 先读 `$repo/prompts/01_script_architect.md`（教学规则）和 [references/spec.md](references/spec.md)（字段与限制）。画面和口播中的每个关键计算结果都要写进 `math_checks`。
4. **校验。** `mvp verify <spec> --strict-pedagogy`，修到返回 0。不要用 `--skip-verify` 绕过。
5. **写场景。** 先读 `$repo/prompts/02_manim_coder.md`。hybrid 模式还要先跑 `mvp boards <boards spec>`，并处理它报告的溢出。
6. **低清试片。** `mvp run <spec> -q l --workers 2 --strict-tts --strict-pedagogy`，按下节验收并修正。
7. **出成片。** 把 `-q l` 换成 `-q h`，重新验收。

只改了一部分时，从受影响的步骤开始，后面的步骤都要重跑：

| 改了什么 | 从哪步开始 |
| :--- | :--- |
| 口播、音色、语速 | `verify` → `tts` → `render` → `qa` → `compose` |
| 画面或场景代码 | `render` → `qa` → `compose` |
| 板书 | `boards` → `render` → `qa` → `compose` |
| 只改字幕文字或 `top_note` | `compose` |

`tts` 和 `render` 的 `--pacing` 必须一致。没有配音就渲染时，每句会按 4 秒估算，不能当成片。

## 验收

**返回 0 不代表成片合格**：`qa` 有警告时也返回 0。逐项检查 `$repo/build/<episode_id>/`：

- `reports/math_verify_report.json`：`passed` 为 true，且 `symbolic_summary.total` 大于 0（没写校验也会算通过）。
- `audio/durations.json`：`fallback_beats` 为空。不为空说明混入了离线机器音，联网后用 `--strict-tts` 重跑。
- `reports/visual_qa_report.json`：`total_frames` 等于 spec 的 beat 总数；逐条处理 `warnings`，确认是误报的要说明理由。
- `frames/final_contact_sheet.png`：**打开看图**，按 `$repo/prompts/03_visual_reviewer.md` 检查遮挡、公式和字幕。
- `video/final.mp4`：存在，且是本次生成的。

向用户汇报成片路径、时长、剩余警告和没有验证的部分。你听不到声音，要请用户试听配音。

## 合集与课程网页

先确认每一集都已 `compose`，再参照 `$repo/specs/sample_course.yaml` 写课程文件：

```powershell
uv run --project $repo mvp bundle <course.yaml>
uv run --project $repo mvp build-site <course.yaml>
```

`bundle` 若警告缺少 `synced_voice.m4a`，对应场景是静音的，要补跑该集的 `compose` 再打包。

## 注意

- 默认的 Edge 配音会把口播文本发给微软在线服务。内容敏感时先征得同意，或改用 `local_dir`、`sapi` 后端。
- `build/` 不进 Git。提交和推送前先征得用户同意，且只提交本次相关的文件。
