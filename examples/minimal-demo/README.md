# minimal-demo —— 零版权最小示例（复利是怎么悄悄滚大的）

本目录是一集「开箱即用」的最小知识科普示例，全部文本与数值均为原创、
零敏感词、零版权素材，用来快速验证仓库的体检、封面与初始化链路。

目录内容：

| 路径 | 说明 |
| :--- | :--- |
| `raw/2026-01-01-compound-interest/文案.txt` | 原创口播稿（复利机制，6 句） |
| `raw/2026-01-01-compound-interest/ground_truth.json` | 与口播稿一致的事实数值卡 |
| `episode.json` | 最小可用的剧集配置（`template: "sticker"`，1920×1080） |
| `assets/narration.txt` | 与口播稿一致的口播文本（供封面文案自动派生） |
| `cover_props.json` | 合规封面文案（已通过内置封面文字合规校验） |
| `make_sample_sheet.py` | 程序化绘制原创几何贴纸素材板（供 `split_stickers` 演示切分） |

## 三步快速开始

以下命令均在仓库根目录执行。

### 1. 体检模板（lint_episode）

```bash
python scripts/tools/lint_episode.py --episode-dir scripts/templates/sticker
```

十项契约（EP001–EP010）必须全部 `OK`，结论 `PASSED`。

### 2. 生成竖横双规格封面（make_cover）

Linux / macOS：

```bash
EPISODE_DIR=examples/minimal-demo python scripts/tools/make_cover.py \
  --skip-gif --skip-package \
  --tag "知识小实验" --line1 "每天多攒一点" --line2 "十年多赚六万三" --takeaway "看懂复利底层机制"
```

Windows PowerShell：

```powershell
$env:EPISODE_DIR = "examples/minimal-demo"
python scripts/tools/make_cover.py --skip-gif --skip-package --tag "知识小实验" --line1 "每天多攒一点" --line2 "十年多赚六万三" --takeaway "看懂复利底层机制"
Remove-Item Env:EPISODE_DIR
```

输出（均写入 `examples/minimal-demo/out/`，已被 `.gitignore` 忽略）：

- `cover_9_16.png`（1080×1920，竖版双安全区母版，居中兼容 3:4）
- `cover_16_9.png`（1920×1080，横版双安全区母版，居中兼容 4:3）
- `cover_props.json`

> 封面渲染零 `~/.agents/` 依赖：未安装外部技能时使用内置封面合规规则与系统/默认字体回退；
> 未安装 `social-publish-pack` 时自动跳过 `out/发布文案包.md` 并打印 INFO。

### 3. 初始化工程骨架 + 贴纸切分（init_episode --skip-tts / split_stickers）

```bash
# 3a. 把示例 raw 投递到仓库级 raw/（只读素材区）
mkdir -p raw && cp -r examples/minimal-demo/raw/2026-01-01-compound-interest raw/

# 3b. 初始化剧集骨架（--skip-tts 无需音频文件；稍后放入音频再跑 build_timeline.py）
python scripts/pipeline/init_episode.py \
  --slug 2026-01-01-compound-interest --title "复利是怎么悄悄滚大的" --skip-tts

# 3c. 贴纸切分：生成原创几何贴纸样张（程序化绘制、零版权；也可替换为你自己的透明 PNG 素材板），
#     再经 run_tool 统一调度切分 / 清理 / 出尺寸表
python examples/minimal-demo/make_sample_sheet.py output/2026-01-01-compound-interest/assets/stickers/sheets/demo.png
python scripts/run_tool.py output/2026-01-01-compound-interest split_stickers --force
python scripts/run_tool.py output/2026-01-01-compound-interest clean_stickers
python scripts/run_tool.py output/2026-01-01-compound-interest gen_sticker_index
```

> 仓库不提交任何二进制贴纸样图；`make_sample_sheet.py` 用 Pillow 现场绘制两格
> 「白刀模边 + 彩色主体」的几何素材板（全部为原创几何形状），供 `split_stickers.py` 切分演示。

说明：

- Windows PowerShell 复制示例 raw 可改用：`New-Item -ItemType Directory -Force raw | Out-Null; Copy-Item -Recurse examples/minimal-demo/raw/2026-01-01-compound-interest raw/`。
- `init_episode` 会把 `ground_truth.json` 复制到 `output/2026-01-01-compound-interest/work/`，
  并保留模板分镜；按 `AGENTS.md` 改完分镜后运行
  `python scripts/tools/lint_episode.py --episode-dir output/2026-01-01-compound-interest` 即可过关。
- `raw/` 一律只读；`output/`、`examples/minimal-demo/out/` 与切分产物均不入 Git。
- 想补音频时，把 `audio.mp3` / `audio.wav` 放入 `raw/2026-01-01-compound-interest/` 后重新运行
  `init_episode.py --slug 2026-01-01-compound-interest --force` 即可（音频优先，无需 TTS 技能）。
