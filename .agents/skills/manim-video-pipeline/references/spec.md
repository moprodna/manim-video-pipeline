# Spec 字段与限制

完整样例（路径相对仓库根目录）：

- `specs/templates/v04_pedagogy_blueprint.yaml`：5 幕教学弧、提示和决策卡。只用于演示 `verify`，没有配套场景，不能渲染。
- `specs/templates/v04_boards_showcase.yaml`：6 种板书布局各自的字段。
- `specs/ep02_pythagoras_sample.yaml` 与 `scenes/ep02_pythagoras_sample.py`：最短的可出片样例，适合检查环境。

## 顶层

| 字段 | 说明 |
| :--- | :--- |
| `episode_id` | 产物目录名 `build/<episode_id>/` |
| `title` / `scene_file` | 标题；场景脚本，相对仓库根目录 |
| `boards_dir` | hybrid 模式的底板目录，建议写绝对路径 |
| `pedagogy` | `strict`、`key_terms`、`max_consecutive_same_layout`、`max_consecutive_dry_walkthrough` |
| `cheat_sheet` | 列表，每项含 `condition`、`method`、`pitfall` |
| `tts` | 见下文 |
| `math_checks` | 见下文 |
| `scenes` | 每项含 `class_name`、`chapter_title`、`beats`，可选 `brief`、`hints`、`page`、`tag` |

`class_name` 必须与场景脚本里的类名一致。`hints` 含 `identify`、`first_step`、`answer`。

## beat

| 字段 | 说明 |
| :--- | :--- |
| `id` | 必填，整集内唯一（也是音频文件名） |
| `speech` | 口播，默认也作字幕 |
| `subtitle` / `tts_override` | 分别覆盖字幕文字、朗读文字 |
| `top_note` | 顶部注释 |
| `formulas` | LaTeX 列表，场景中用 `self.formula_tex(beat_id, index)` 读取 |
| `stage` | `hook` / `identify` / `walkthrough` / `checkpoint` / `transfer` |
| `layout` | `hero_intuition` / `decision_tree` / `split_board` / `focus_zoom` / `pause_challenge` / `transfer_matrix` |
| `why` / `misconception` | 原理；常见误解 |
| `question` / `pause_seconds` | 思考暂停用 |
| `board` | hybrid 模式必填，对应板书的 `key` |

## tts

- `backend`：`edge`（默认，联网）、`sapi`（Windows 离线）、`local_dir`（真人录音）、`http_api`（自建服务）。
- `voice`、`rate`、`pronunciation_map`（读错的词在这里改）。
- `local_dir`：目录内按 `<beat_id>.mp3|wav|m4a|flac` 命名，建议写绝对路径。
- `http_api`：`url`、`headers`、`payload`、`text_field`、`format`、`timeout`。不要把密钥写进会提交的 spec。

## math_checks

每项含 `id`、`kind`、`description`，其余字段取决于 `kind`：

| `kind` | 字段 |
| :--- | :--- |
| `equality`（默认） | `lhs`、`rhs` |
| `cauchy_riemann` | `u`、`v` |
| `residue` | `expr`、`pole`、`expected`，可选 `var` |
| `limit` | `expr`、`point`、`expected`，可选 `var` |
| `contour_power_integral` | `n`、`expected` |

表达式用 SymPy 语法，如 `x**2`、`2*pi*I`、`Min(5, 8-5)`。它们会被求值执行，不要直接运行来源不明的 spec。校验器不会比对公式与 `math_checks`，两边一致要自己保证。

## 已知限制

- `\left\{ … \right.` 会被误判为括号不匹配，分段函数改用 `\begin{cases} … \end{cases}`。
- 字幕和 `top_note` 不要含 `{}`（会被字幕引擎当成样式而隐藏），也不要换行。
- 口播里不要写 LaTeX；`12πi` 这类写法会读错，用 `tts_override` 写成口语。
- 同一 beat 内的长字幕，各句开头四个字不要相同，否则切分时间会错位。
- `sapi` 不能处理中文单引号 `‘’`。
- `--concurrency` 对 `http_api` 不生效，本地 GPU 服务要自行限流。
- 课程网页的标题和 `cheat_sheet` 不要出现 `a<b` 这种紧挨字母的小于号，写成 `a < b`。
- HTML 板书需要在仓库根目录能找到 `playwright` 模块。缺失时先征得用户同意，再执行 `npm install playwright`。
