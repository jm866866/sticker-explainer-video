# sticker-explainer-video — Agent 根契约

Python 3.10+（推荐 3.12+，依赖见 `scripts/requirements.txt`）。开箱自带：贴纸切分/清理/索引、双安全区封面、逐句时间轴、EP001–EP010 体检、CI 门禁；可选外部接入见 `.env.example`（缺失自动降级）。

## 流水线（按序，不跳步）

1. `raw/<slug>/` 放 `文案.txt`（或 `.srt`）与音频（可选）；`raw/` 只读。
2. `python scripts/pipeline/init_episode.py --slug <slug> [--skip-tts]`（音频优先；无音频且无外部配音时用 `--skip-tts` 建骨架）。
3. 核对 `raw/<slug>/ground_truth.json`：正文每个数字必须有依据，禁止编造。
4. 改 `project/js/model.js` 与 `project/compositions/scene-*.html`；贴纸经 `split_stickers`、`clean_stickers`、`gen_sticker_index` 入库（`ingest_sticker.py` 做白底抠图）。
5. `python scripts/tools/make_cover.py --skip-gif` 出 `cover_9_16.png` / `cover_16_9.png`；封面禁省略号截断与限流词。
6. `python scripts/tools/lint_episode.py --episode-dir output/<slug>` 十项全过，再渲染交付（可选 HyperFrames CLI）。

## 叙事与动效

- 叙事骨架：3 秒钩子 → 起态与触发动作 → 机制拆解 → 结论与行动建议；单集闭环。
- 因果动效：只用 `fromTo()` + `paused: true` 时间轴；只做因果驱动的动作；禁补间 `.clip`、禁静态值 `lerp()`（除非 `allow-lerp`）。
- 数据 SSOT：画面数值取自 `project/js/model.js`，与 `ground_truth.json` 一致；免责角标与安全区不可动。

## 门禁与边界

- `python scripts/doctor.py`（硬性：Python 3.10+、Pillow）；`python scripts/ci_check.py` 必须 `ALL PASSED`。
- `python scripts/run_tool.py <slug-or-dir> <tool>` 统一调度；`pytest scripts/tests -q` 回归。
- `raw/` 只读；不提交 `.env`、`output/`、媒体大文件；素材禁止绝对路径与上级目录穿越；外部脚本先审后跑。
