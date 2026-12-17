---
name: sticker-explainer-video
description: 用「奶油纸底 + 草坪网格 + 彩色贴纸」视觉风格（sticker）生产 16:9 横屏 / 9:16 竖屏知识科普短视频的完整流水线：raw 投递 → 骨架初始化 → 贴纸切分与抠图 → 真实音频逐句时间轴 → EP001-EP010 契约体检 → 双安全区封面（9:16 兼容 3:4、16:9 兼容 4:3）→ CI 门禁。当用户说「做一期贴纸风知识视频」「出双画幅知识科普短视频」「用 sticker 模板初始化一集」「复刻这套知识科普流水线」时使用。
---

# sticker-explainer-video

贴纸风双画幅（16:9 横屏 + 9:16 竖屏）知识科普短视频生产与体检流水线。唯一模板 `sticker`，适用于任意科普主题。

## 何时用

- 要按固定「奶油纸底 + 草坪网格 + 彩色贴纸」风格产出一集知识科普短视频，并从 `raw/` 一路做到可发布的成片 + 双规格封面。
- 要复用本仓的原子脚本（贴纸切分/清理、时间轴、体检、封面、门禁），而不是从零手搓。

## 生产流水线（按序执行，不得跳步）

1. **投递**：在 `raw/<YYYY-MM-DD-选题>/` 放入 `文案.txt`（或 `.srt`）与事实数值卡 `ground_truth.json`；`raw/` 只读。
2. **初始化**：`python scripts/pipeline/init_episode.py --slug <slug> [--title ...] [--skip-tts]`。`raw/` 已有音频优先；需要合成时调用可选外部配音技能；无音频且未配置技能时用 `--skip-tts` 只建骨架。
3. **素材**：白底生图经 `scripts/pipeline/ingest_sticker.py` 转透明 PNG；素材板经 `split_stickers` → `clean_stickers` → `gen_sticker_index` 入库（可经 `scripts/run_tool.py <slug-or-dir> <tool>` 统一调度）。
4. **分镜**：按 `ground_truth.json` 改写 `project/js/model.js` 与 `project/compositions/scene-*.html`，替换模板占位符。
5. **时间轴**：放入真实旁白音频后运行 `python scripts/run_tool.py output/<slug> build_timeline`（或 `EPISODE_DIR=output/<slug> python scripts/tools/build_timeline.py`）。
6. **体检**：`python scripts/tools/lint_episode.py --episode-dir output/<slug>`（EP001–EP010 全过）。
7. **封面**：`python scripts/tools/make_cover.py --skip-gif` 输出 `out/cover_9_16.png`（1080×1920）与 `out/cover_16_9.png`（1920×1080）；可加 `--qa-safezone` / `--emit-crops`。
8. **渲染与发布**：用 HyperFrames CLI 渲染 `output/<slug>/<outputName>`（可选 `--gpu`，失败回退软编）；多平台发布文案为可选外部技能；未实测通过不得宣称交付。

## 关键脚本

| 脚本 | 作用 |
| :--- | :--- |
| `scripts/ci_check.py` | 四道闸只读门禁（py_compile / pytest / lint_episodes / repo_hygiene） |
| `scripts/doctor.py` | 环境体检（硬性：Python >= 3.10、Pillow） |
| `scripts/run_tool.py` | 零拷贝统一调度 `scripts/tools/*.py` 与可选外部技能 |
| `scripts/pipeline/init_episode.py` | 从 `raw/` 初始化剧集（音频优先 / `--skip-tts` 骨架） |
| `scripts/pipeline/ingest_sticker.py` | 白底生图 → 透明贴纸 + 双底色自检图 |
| `scripts/tools/split_stickers.py` | 素材板 → 透明切片 + `out/stickers.json` |
| `scripts/tools/clean_stickers.py` | 清理切片残片（含贴边孤悬小块擦除） |
| `scripts/tools/gen_sticker_index.py` | `out/stickers.json` → `project/js/sticker-size.js` |
| `scripts/tools/build_timeline.py` | 真实音频逐句时间轴与字幕轨同步 |
| `scripts/tools/lint_episode.py` | EP001–EP010 契约体检 |
| `scripts/tools/make_cover.py` | 9:16 + 16:9 双安全区母版封面与 QA |

## 硬规则

- **视觉唯一**：`sticker` 模板，奶油纸底 + 草坪网格 + 彩色贴纸，full-bleed 通铺；字幕与免责角标严守安全区。
- **叙事闭环**：3 秒钩子 → 起态与触发动作 → 底层机制拆解 → 结论与行动建议；单集闭环，不为凑时长强拆上下集。
- **因果动效**：GSAP 只用 `fromTo()` 且时间轴 `paused: true`；禁止补间 `.clip` 容器与静态值 `lerp()`。
- **事实可核**：画面数字只来自 `project/js/model.js`，并与 `raw/<slug>/ground_truth.json` 逐项一致。
- **`raw/` 只读**：绝不修改或删除；`output/`、媒体资产与 `.env` 不入 Git。

## 参考资料（按需读）

- Agent 根契约与边界：[AGENTS.md](AGENTS.md)
- 依赖清单：[scripts/requirements.txt](scripts/requirements.txt)
- 资产契约与开源素材替换：[assets/README.md](assets/README.md)
- 最小示例：[examples/minimal-demo/README.md](examples/minimal-demo/README.md)
- 可选外部接入配置：[.env.example](.env.example)

## 能力边界与可选外部依赖

- **开箱自带**：贴纸管线、白底抠图、时间轴、EP001–EP010 体检、双安全区封面（含内置合规兜底）、CI 门禁与 doctor。
- **可选外部接入**（未装则降级/跳过）：写稿与合规词库、克隆音色配音、封面契约技能、HyperFrames 渲染与验收、多平台发布文案。路径见 `.env.example`。

## 目录

`raw/` 只读投递箱 · `assets/` 本地素材与字体（不入 Git）· `scripts/` 原子脚本、模板与测试 · `examples/` 零版权示例 · `output/` 本地生成剧集（不入 Git）。
