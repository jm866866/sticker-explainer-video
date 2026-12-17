# sticker-explainer-video

「奶油纸底 + 草坪网格 + 彩色贴纸」视觉风格的知识科普短视频**双画幅（16:9 横屏 / 9:16 竖屏）生产与体检流水线**，以 Agent Skill 形式开源，MIT 许可。

一条内容从 `raw/` 投递、工程骨架初始化、贴纸素材处理、逐句时间轴、EP001–EP010 契约体检，到双安全区封面（9:16 居中兼容 3:4、16:9 居中兼容 4:3），全链路脚本化、可门禁、可回归测试。

## 它能干什么

- `raw/` 投递箱 → 基础配置（`scripts/tools/episode_config.py`）
- 一键初始化剧集骨架，音频优先、可选外部配音、`--skip-tts` 骨架模式（`scripts/pipeline/init_episode.py`）
- 白底生图转透明贴纸并生成双底色自检图（`scripts/pipeline/ingest_sticker.py`）
- 贴纸素材板切分 / 清理 / 前端尺寸表（`scripts/tools/split_stickers.py`、`clean_stickers.py`、`gen_sticker_index.py`）
- 真实旁白逐句时间轴与字幕轨同步（`scripts/tools/build_timeline.py`）
- 剧集契约机械体检 EP001–EP010（`scripts/tools/lint_episode.py`）
- 双安全区母版封面 + 安全区 QA + 无损裁切（`scripts/tools/make_cover.py`）
- 环境体检与四道闸 CI 门禁（`scripts/doctor.py`、`scripts/ci_check.py`）

## 快速开始

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r scripts/requirements.txt

# 环境体检（硬性：Python >= 3.10、Pillow；其余可选依赖只提示 OPTIONAL）
python scripts/doctor.py

# 全量只读门禁（py_compile / pytest / lint_episodes / repo_hygiene）
python scripts/ci_check.py
```

> 可选外部工具：`ffmpeg` / `ffprobe`（真实音频时间轴与预览 GIF）、Node.js（HyperFrames 渲染）、HyperFrames CLI（`npx hyperframes`）。未安装时不会阻断开箱门禁与封面生成。

## 最小示例（examples/minimal-demo）

仓库自带一集零版权示例《复利是怎么悄悄滚大的》，三步跑通核心脚本：

```bash
# 1. 体检模板（EP001-EP010 全部 OK）
python scripts/tools/lint_episode.py --episode-dir scripts/templates/sticker

# 2. 用示例剧集生成 9:16 与 16:9 双安全区封面（输出到 examples/minimal-demo/out/）
EPISODE_DIR=examples/minimal-demo python scripts/tools/make_cover.py \
  --skip-gif --skip-package \
  --tag "知识小实验" --line1 "每天多攒一点" --line2 "十年多赚六万三" --takeaway "看懂复利底层机制"

# 3. 复制示例 raw 到仓库 raw/ 后初始化工程骨架（--skip-tts 无需音频）
mkdir -p raw && cp -r examples/minimal-demo/raw/2026-01-01-compound-interest raw/
python scripts/pipeline/init_episode.py \
  --slug 2026-01-01-compound-interest --title "复利是怎么悄悄滚大的" --skip-tts
# 贴纸切分（先现场生成原创几何样张，再经统一入口调度）
python examples/minimal-demo/make_sample_sheet.py output/2026-01-01-compound-interest/assets/stickers/sheets/demo.png
python scripts/run_tool.py output/2026-01-01-compound-interest split_stickers --force
python scripts/run_tool.py output/2026-01-01-compound-interest clean_stickers
python scripts/run_tool.py output/2026-01-01-compound-interest gen_sticker_index
```

Windows PowerShell 写法与更多说明见 [examples/minimal-demo/README.md](examples/minimal-demo/README.md)。

## 目录结构

| 目录 | 用途 |
| :--- | :--- |
| `raw/` | 只读事实源与一级投递箱（本地使用，不入 Git） |
| `assets/` | 本地贴纸、音频与字体资产库（不入 Git，契约见 [assets/README.md](assets/README.md)） |
| `scripts/lib/` | 内置核心库：`sticker_kit.py` 贴纸管线、`_cover_contract_fallback.py` 封面契约兜底 |
| `scripts/tools/` | 原子工具：时间轴、体检、封面、贴纸切分/清理/索引、配置解析 |
| `scripts/pipeline/` | 初始化与贴纸入库入口 |
| `scripts/templates/sticker/` | 唯一模板：HyperFrames 多场景骨架与 `episode.json` |
| `scripts/tests/` | 回归测试（核心测试零外部技能依赖） |
| `examples/minimal-demo/` | 零版权最小示例（原创文案 + 事实数值卡 + 封面文案） |
| `output/` | 本地生成剧集与交付包（不入 Git） |

Agent 行为边界与流水线契约见 [AGENTS.md](AGENTS.md)（与 `CLAUDE.md` 内容一致，供不同客户端读取）。
Skill 入口说明见 [SKILL.md](SKILL.md)。

## 能力边界与可选外部依赖

本仓**开箱自带**（克隆即用，无需任何外部技能或 `~/.agents/` 目录）：

- `sticker_kit.py` 贴纸切分 / 清理 / 索引；`ingest_sticker.py` 白底抠图
- `make_cover.py` 双安全区封面（内置纯标准库封面文字合规与安全区几何兜底，字体逐级回退至系统/默认字体）
- `build_timeline.py` 真实音频逐句时间轴（需 `ffmpeg`/`ffprobe`）
- `lint_episode.py` EP001–EP010 契约体检；`ci_check.py` 四道闸；`doctor.py` 环境体检
- `run_tool.py` 统一工具调度入口（本地 `scripts/tools/*.py` 始终可用）

**可选外部接入**（按需通过 `.env.example` 中的环境变量配置；未安装时对应环节优雅降级或跳过，不影响开箱门禁）：

| 环节 | 环境变量 | 未安装时的行为 |
| :--- | :--- | :--- |
| 写稿 / 合规词库 | `BIQIAOBAO_SCRIPT_WRITER_DIR` | 跳过可选占坑状态刷新；相关集成测试自动跳过 |
| 封面契约 | `BIQIAOBAO_COVER_GENERATOR_DIR` | 回退到 `scripts/lib/_cover_contract_fallback.py` |
| 克隆音色配音 | `VOICE_CLONE_TTS_SKILL_DIR` | `raw/` 已有音频直接使用；否则提示放音频、`--skip-tts` 或配置该变量 |
| 多平台发布文案 | `SOCIAL_PUBLISH_PACK_SKILL_DIR` | `make_cover.py` 打印 INFO 并跳过 `out/发布文案包.md` |
| 渲染 / 渲染验收 | HyperFrames CLI、`HYPERFRAMES_RENDER_VERIFY_DIR` | 不影响体检与封面；渲染需自行安装 |

## 资产

仓库**不包含**任何贴纸、音频或字体二进制文件（`assets/stickers/`、`assets/audio/`、`assets/fonts/` 均在 `.gitignore` 中）。
目录约定与开源素材替换指南见 [assets/README.md](assets/README.md)。

## 配置

复制 `.env.example` 为 `.env` 并按需填写可选外部技能目录。`.env` 已被 `.gitignore` 忽略，切勿提交真实密钥。

## 贡献

见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 免责声明 / Disclaimer

本仓库仅开源**短视频生产工作流、脚本与模板规范**，不包含任何受版权保护的角色图像、音频或商业字体。
示例文案与数值均为原创。公开分发或商用前请按 [assets/README.md](assets/README.md) 自备原创或已获授权的视觉、字体与音源素材。

## 许可

[MIT](LICENSE)。
