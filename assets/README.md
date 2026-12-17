# assets —— 本地资产库（不入 Git）

本仓库不发布任何媒体原料。运行流水线前请在本目录下自备以下资产，目录名与用法必须与脚本约定一致。
`assets/stickers/`、`assets/audio/`、`assets/fonts/` 均已在 `.gitignore` 中忽略；缺失时 `scripts/doctor.py` 只打印 OPTIONAL，不影响开箱门禁与封面生成。

## 目录契约

| 目录 | 内容 | 用途 |
| :--- | :--- | :--- |
| `assets/stickers/sheets/` | 白底或透明底的横排贴纸素材板（PNG / WebP，角色 `char_*.png`、道具 `props_*.png`） | `split_stickers.py` 切分；`init_episode.py --shared` 从公共库复制到剧集 |
| `assets/stickers/split/` | 切分后的独立透明 PNG（由 `split_stickers.py` 生成） | 渲染引用；`clean_stickers.py` 清理；`gen_sticker_index.py` 写尺寸表 |
| `assets/stickers/` | 单张透明贴纸（如 `char_demo.png`）或 `ingest_sticker.py` 入库产物 | 封面选图、`--shared` 单张复用 |
| `assets/audio/bgm/` | 背景音乐 PCM WAV（已做响度标准化，默认文件名 `bgm_main.wav`） | `build_timeline.py` 自动挂入 `<audio id="bgm-main">` 并循环平铺 |
| `assets/audio/sfx/` | 动作对齐音效 WAV（如 `pop.wav`、`ding.wav` 等，可自备） | `init_episode.py` 复制到剧集 `assets/audio/sfx/` 供渲染使用 |
| `assets/fonts/` | 中文字体（`.otf` / `.ttf`），默认期望 `NotoSansSC-Bold.otf`、`NotoSansSC-Regular.otf`、`CascadiaMono.ttf` | HyperFrames 模板 `@font-face` 与 `make_cover.py` 封面压字 |

## 脚本读取约定

- `split_stickers.py` 只认 `assets/stickers/sheets/` 下的 `*.png` / `*.webp`，或在 `episode.json` 的 `stickers` 中声明的素材板名。
- `clean_stickers.py` 需要同目录 `out/stickers.json` 存在（先跑 `split_stickers.py`）。
- `gen_sticker_index.py` 读取 `out/stickers.json` 与 `episode.json`，写入 `project/js/sticker-size.js`。
- `make_cover.py` 的字体回退顺序：剧集 `assets/fonts/` → 仓库 `assets/fonts/` → 常见系统 CJK / 无衬线字体 → Pillow 内置默认字体（保证任何环境都能出图）。
- `build_timeline.py` 仅在 `assets/audio/bgm/bgm_main.wav` 存在时才挂 BGM 音轨。
- `lint_episode.py` 的 EP005 仅允许模板已声明的 4 个离线字体文件名（`NotoSansSC-Bold.otf`、`NotoSansSC-Regular.otf`、`SourceHanSerifSC-Heavy.ttf`、`CascadiaMono.ttf`）；替换字体时请保留同名文件或同步修改模板 `@font-face` 与 `lint_episode.py` 的 `ALLOWED_FONT_FILES`。

## 用开源 / 自制素材替换默认素材

仓库本身不附带任何贴纸、音频或字体文件。为了让公开分发与商用合规，请使用原创或可商用授权的素材：

### 贴纸素材板

- 用原创或 CC0 角色 / 道具贴纸，保持平涂卡通风、粗黑描边、高饱和配色即可沿用现有流水线。
- 素材板以**透明底横排**或**纯白底**（走 `ingest_sticker.py` 抠图）为宜；白刀模边会被 `split_stickers.py` / `clean_stickers.py` 保留。
- 命名约定：角色 `char_<name>.png`，道具 `props_<name>.png`；在 `episode.json` 的 `stickers` 中按格数列出名称。

### 字体（封面压字与模板字幕）

改用开源可商用字体，放 `assets/fonts/`，并同步更新模板 `@font-face` 与允许清单。常用 SIL OFL 字体：

- 思源黑体 Noto Sans SC / Source Han Sans（SIL OFL 1.1）
- 得意黑 Smiley Sans（SIL OFL 1.1）
- 霞鹜文楷 LXGW WenKai（SIL OFL 1.1）
- Cascadia Code / Cascadia Mono（SIL OFL 1.1）

> 各家授权条款以官方为准，商用前自行核对。

### BGM / SFX

用 CC0 / 免版权音源（如 Freesound 的 CC0 素材、Pixabay Music），保持 **WAV 格式 + 响度标准化**（BGM 约 −19 ~ −23 LUFS、限峰 −3 dBTP），文件名与 `audio/bgm/`、`audio/sfx/` 约定一致。

### 替换后的校验

- `python scripts/doctor.py` 会列出 `assets/fonts/`、`assets/stickers/`、`assets/audio/` 的文件数量（为空时仅 OPTIONAL 提示）。
- 大文件一律不入 Git（见根目录 `.gitignore`），保持仓库轻量。
