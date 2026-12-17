#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按视频模板风格一对一生成竖横双安全区母版封面（9:16 居中兼容 3:4 + 16:9 居中兼容 4:3）、预览 GIF 与可选发布文案包。

默认输出文件：
  - `out/cover_9_16.png`   (1080×1920，竖版双安全区母版：核心要素严格收束在居中 3:4 y:240..1680，兼容抖音/快手/小红书/视频号)
  - `out/cover_16_9.png`   (1920×1080，横版双安全区母版：核心要素严格收束在居中 4:3 x:240..1680，兼容 B站/横版图文)
  - `out/cover_props.json` (本集封面文案与素材配置，可微调后重渲)
  - `out/preview.gif`      (当存在成片 MP4 或 work/frames 时自动生成)
  - `out/发布文案包.md`    (仅在检测到可选外部技能 social-publish-pack 时生成；可用 --skip-package 跳过)
可选调试/派生：
  - `--qa-safezone`        (输出带红罩+黄框安全区标注的 `qa_vertical_safezone.png` / `qa_horizontal_safezone.png`)
  - `--emit-crops`         (按需无损居中裁切另存 `cover_3_4.png` / `cover_4_3.png`)

依赖边界：
  - 封面文字合规与安全区几何优先使用可选技能 `biqiaobao-cover-generator` 的 `cover_contract`，
    不可用时回退到仓库内置的 `scripts/lib/_cover_contract_fallback.py`（纯标准库）；
  - `social_package` 为可选依赖，缺失时跳过发布文案包生成并打印 INFO，不影响双规格封面输出；
  - 字体按「剧集 fonts → 仓库 fonts → 常见系统字体 → Pillow 内置默认字体」逐级回退。
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFilter, ImageFont

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

TOOLS_DIR = pathlib.Path(__file__).resolve().parent
LIB_DIR = TOOLS_DIR.parent / "lib"
_REPO_ROOT = TOOLS_DIR.parent.parent
for _p in (TOOLS_DIR, LIB_DIR):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from _env_loader import load_repo_env  # noqa: E402

load_repo_env(_REPO_ROOT)

from episode_config import load_episode, resolve_episode_root  # noqa: E402

try:
    _LANCZOS = Image.Resampling.LANCZOS
except AttributeError:  # Pillow < 9.1
    _LANCZOS = Image.LANCZOS


def _skill_script_dirs(env_var: str, skill_name: str) -> list[pathlib.Path]:
    """返回某可选外部技能的 scripts 目录候选列表（环境变量优先，其次 ~/.agents/skills）。"""
    dirs: list[pathlib.Path] = []
    env_val = os.environ.get(env_var, "").strip()
    if env_val:
        dirs.append(pathlib.Path(env_val).expanduser() / "scripts")
    dirs.append(pathlib.Path.home() / ".agents" / "skills" / skill_name / "scripts")
    return dirs


def _load_cover_contract():
    """加载封面契约：优先外部技能 cover_contract，缺失时回退内置纯标准库实现。"""
    for cand in _skill_script_dirs("BIQIAOBAO_COVER_GENERATOR_DIR", "biqiaobao-cover-generator"):
        if not cand.is_dir():
            continue
        sys.path.insert(0, str(cand))
        try:
            import cover_contract  # type: ignore
            return cover_contract
        except Exception:  # noqa: BLE001 —— 外部契约不可用则继续回退
            try:
                sys.path.remove(str(cand))
            except ValueError:
                pass
    if str(LIB_DIR) not in sys.path:
        sys.path.insert(0, str(LIB_DIR))
    import _cover_contract_fallback as cover_contract  # type: ignore
    return cover_contract


def _load_social_package():
    """加载可选外部技能 social_package；未安装或导入失败时返回 None（绝不阻断封面生成）。"""
    for env_var, skill_name in (
        ("SOCIAL_PUBLISH_PACK_SKILL_DIR", "social-publish-pack"),
        ("CN_SOCIAL_PACKAGE_SKILL_DIR", "social-publish-pack"),
    ):
        for cand in _skill_script_dirs(env_var, skill_name):
            if not cand.is_dir():
                continue
            if str(cand) not in sys.path:
                sys.path.insert(0, str(cand))
            try:
                import social_package  # type: ignore
                return social_package
            except Exception:  # noqa: BLE001
                continue
    return None


_cover_contract = _load_cover_contract()
COVER_ELLIPSIS_RE = _cover_contract.COVER_ELLIPSIS_RE
COVER_FORBIDDEN_TEXT_RE = _cover_contract.COVER_FORBIDDEN_TEXT_RE
DUAL_SAFE_ZONES = _cover_contract.DUAL_SAFE_ZONES
assert_cover_text_compliant = _cover_contract.assert_cover_text_compliant

_social_package = _load_social_package()

ROOT = resolve_episode_root(fallback_file=__file__)
OUT = ROOT / "out"
FRAMES = ROOT / "work" / "frames"

COVER_SIZES = {
    "9_16": tuple(int(v) for v in DUAL_SAFE_ZONES["9:16"]["canvas"]),
    "16_9": tuple(int(v) for v in DUAL_SAFE_ZONES["16:9"]["canvas"]),
}
COVER_STYLES = ("sticker",)
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


# --------------------------------------------------------------------------- #
# 旁白读取（本地实现，不依赖外部发布文案技能）
# --------------------------------------------------------------------------- #
def _extract_srt_lines(srt_path: pathlib.Path) -> list[str]:
    lines: list[str] = []
    try:
        raw = srt_path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []
    for block in re.split(r"\r?\n\s*\r?\n", raw):
        rows = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(rows) < 3 or "-->" not in rows[1]:
            continue
        text = "".join(rows[2:]).strip()
        if text:
            lines.append(text)
    return lines


def load_episode_narration(root: pathlib.Path) -> list[str]:
    """读取剧集口播台词列表（优先 out/timeline.json，其次 narration.txt / .srt）。"""
    root = pathlib.Path(root)
    tl_path = root / "out" / "timeline.json"
    if tl_path.is_file():
        try:
            tl = json.loads(tl_path.read_text(encoding="utf-8"))
            sents = [
                str(s.get("text") or "").strip()
                for s in tl.get("sentences", [])
                if str(s.get("text") or "").strip()
            ]
            if sents:
                return sents
        except Exception:  # noqa: BLE001
            pass
    for rel in ("assets/narration.txt", "assets/文案.txt", "文案.txt"):
        p = root / rel
        if p.is_file():
            lines = [
                ln.strip()
                for ln in p.read_text(encoding="utf-8-sig", errors="replace").splitlines()
                if ln.strip() and not ln.strip().startswith("#")
            ]
            if lines:
                return lines
    for rel in ("assets/narration.srt", "out/captions.srt"):
        p = root / rel
        if p.is_file():
            lines = _extract_srt_lines(p)
            if lines:
                return lines
    return []


def _strip_punct(text: str) -> str:
    return re.sub(r"^[，,。\.、；;：:\s]+|[，,。\.、；;：:\s]+$", "", text or "").strip()


def _soft_strip(text: str) -> str:
    return re.sub(r"^[，,。\.、；;：:\s]+|[。\.；;：:\s]+$", "", text or "").strip()


def _hex_rgba(val: str, alpha: int = 255) -> tuple[int, int, int, int]:
    s = (val or "#000000").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return (0, 0, 0, alpha)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), alpha)


# --------------------------------------------------------------------------- #
# 字体加载（跨平台逐级回退）
# --------------------------------------------------------------------------- #
def _font_candidates(mono: bool) -> list[pathlib.Path]:
    ep_fonts = ROOT / "assets" / "fonts"
    proj_fonts = ROOT / "project" / "assets" / "fonts"
    repo_fonts = _REPO_ROOT / "assets" / "fonts"
    win_fonts = pathlib.Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    candidates: list[pathlib.Path] = []
    if mono:
        for d in (ep_fonts, proj_fonts, repo_fonts):
            candidates.extend([
                d / "CascadiaMono.ttf",
                d / "consolab.ttf",
                d / "DejaVuSansMono-Bold.ttf",
            ])
        candidates.extend([
            win_fonts / "CascadiaMono.ttf",
            win_fonts / "consola.ttf",
            win_fonts / "consolab.ttf",
            pathlib.Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"),
            pathlib.Path("/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf"),
            pathlib.Path("/System/Library/Fonts/Menlo.ttc"),
        ])
    else:
        for d in (ep_fonts, proj_fonts, repo_fonts):
            candidates.extend([
                d / "NotoSansSC-Bold.otf",
                d / "NotoSansSC-Medium.otf",
                d / "NotoSansSC-Regular.otf",
                d / "SourceHanSerifSC-Heavy.ttf",
            ])
        candidates.extend([
            win_fonts / "msyhbd.ttc",
            win_fonts / "msyh.ttc",
            win_fonts / "simhei.ttf",
            win_fonts / "SourceHanSansCN-Heavy.otf",
            win_fonts / "NotoSansSC-Bold.otf",
            pathlib.Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
            pathlib.Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"),
            pathlib.Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
            pathlib.Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            pathlib.Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
            pathlib.Path("/System/Library/Fonts/PingFang.ttc"),
            pathlib.Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
            pathlib.Path("/Library/Fonts/Arial Bold.ttf"),
        ])
    return candidates


def _default_font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except Exception:  # noqa: BLE001 —— Pillow < 10.1 不支持 size 参数
        return ImageFont.load_default()


def load_font(size: int, mono: bool = False):
    """按优先级加载字体：剧集字体目录 → 仓库字体目录 → 常见系统字体 → Pillow 内置默认字体。"""
    seen: set[str] = set()
    for c in _font_candidates(mono):
        key = str(c).lower()
        if key in seen:
            continue
        seen.add(key)
        if c.is_file():
            try:
                return ImageFont.truetype(str(c), size)
            except OSError:
                continue
    return _default_font(size)


def _is_freetype(font: Any) -> bool:
    return isinstance(font, ImageFont.FreeTypeFont)


def _text_bbox(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, font: Any,
               stroke_width: int = 0) -> tuple[int, int, int, int]:
    """兼容 FreeType 与 Pillow 内置位图默认字体的 textbbox 封装。"""
    sw = stroke_width if _is_freetype(font) else 0
    try:
        return draw.textbbox(xy, text or " ", font=font, stroke_width=sw)
    except Exception:  # noqa: BLE001 —— 极老版本 Pillow 的位图字体兜底
        try:
            return draw.textbbox(xy, text or " ", font=font)
        except Exception:  # noqa: BLE001 —— 最后按字符数估算，保证任何环境都能出图
            approx_w = max(1, len(text or " ")) * 16
            return (xy[0], xy[1], xy[0] + approx_w, xy[1] + 20)


def fit_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    start_size: int,
    min_size: int = 28,
    stroke_width: int = 8,
):
    """自适应字号，确保封面大字绝不超出安全区宽度。"""
    size = start_size
    while size >= min_size:
        font = load_font(size)
        bbox = _text_bbox(draw, (0, 0), text, font, stroke_width)
        if (bbox[2] - bbox[0]) <= max_width:
            return font
        size -= 4
    return load_font(min_size)


def _draw_text_stroke_shadow(
    draw: ImageDraw.ImageDraw,
    pos: tuple[int, int],
    text: str,
    font: Any,
    fill: str,
    stroke_fill: str,
    stroke_width: int = 8,
    shadow_offset: tuple[int, int] = (0, 8),
    shadow_color: tuple[int, int, int, int] = (0, 0, 0, 140),
) -> None:
    x, y = pos
    sx, sy = shadow_offset
    if _is_freetype(font):
        if (sx or sy) and shadow_color[3] > 0:
            draw.text(
                (x + sx, y + sy),
                text,
                font=font,
                fill=shadow_color,
                stroke_width=stroke_width + 2,
                stroke_fill=shadow_color,
            )
        draw.text(
            (x, y),
            text,
            font=font,
            fill=fill,
            stroke_width=stroke_width,
            stroke_fill=stroke_fill,
        )
    else:
        # 位图默认字体不支持 stroke_width，降级为普通绘制，保证任何环境都能出图
        if (sx or sy) and shadow_color[3] > 0:
            draw.text((x + sx, y + sy), text, font=font, fill=shadow_color)
        draw.text((x, y), text, font=font, fill=fill)


def build_cover_props(
    lines: list[str],
    cfg: dict,
    *,
    style: str,
) -> dict:
    """从本集口播稿与 episode.json 自动派生封面配置，保证封面与正片同题同风。"""
    title = cfg.get("title") or ROOT.name
    top_label = cfg.get("topLabel") or "知识小实验"

    clean_title = re.sub(r"\s*·\s*彩色贴纸风\s*$", "", title).strip()
    clean_title = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", clean_title).strip() or "深度拆解"
    clean_title = re.sub(r"\s+", " ", clean_title.replace("_", " ")).strip()

    effective_lines = lines[:] if lines else [clean_title]

    def clip(text: str, limit: int, keep_end: bool = False) -> str:
        t = _strip_punct(text)
        if not t:
            return ""
        if keep_end and t[-1] in "？！?!":
            end = t[-1]
            body = t[:-1]
            if len(t) <= limit:
                return t
            return body[: max(1, limit - 2)] + "…" + end
        return t if len(t) <= limit else t[: max(1, limit - 1)] + "…"

    hook_source = effective_lines[0]
    parts = [p for p in re.split(r"[，,；;]", hook_source) if p.strip()]
    if len(parts) >= 2:
        line1 = parts[0]
        line2 = "，".join(parts[1:])
    else:
        line1 = hook_source
        line2 = effective_lines[1] if len(effective_lines) > 1 else clean_title

    takeaway = effective_lines[-1] if len(effective_lines) > 1 else clean_title
    takeaway = re.sub(r"^(记住|所以说|总之|切记)[，,]?", "", takeaway)
    takeaway_clean = _soft_strip(takeaway)
    if len(takeaway_clean) > 22:
        takeaway_clean = takeaway_clean[:21] + "…"

    tag = f"{top_label} · {clean_title}" if top_label not in clean_title else clean_title
    props = {
        "style": style,
        "tagText": tag[:20],
        "hookLine1": clip(line1, 12),
        "hookLine2": clip(line2, 14, keep_end=True),
        "takeawayText": takeaway_clean,
    }
    return props


def _pick_sticker_asset(kind: str) -> Optional[pathlib.Path]:
    """优先从本集 assets/stickers 挑贴纸，其次仓库公共 assets/stickers 目录。"""
    search_dirs = [
        ROOT / "assets" / "stickers" / "split",
        ROOT / "assets" / "stickers",
        _REPO_ROOT / "assets" / "stickers" / "split",
        _REPO_ROOT / "assets" / "stickers",
    ]
    if kind == "character":
        prefixes = ("char_", "character_")
    else:
        prefixes = ("props_", "prop_", "item_")

    seen: set[pathlib.Path] = set()
    for d in search_dirs:
        if not d.is_dir() or d in seen:
            continue
        seen.add(d)
        pngs = sorted(d.glob("*.png"))
        for p in pngs:
            if p.name.startswith(prefixes):
                return p
        if kind == "character" and pngs:
            return pngs[0]
    return None


def _trim_alpha(im: Image.Image) -> Image.Image:
    rgba = im.convert("RGBA")
    alpha = rgba.getchannel("A")
    mask = alpha.point(lambda a: 255 if a > 12 else 0)
    bbox = mask.getbbox()
    return rgba.crop(bbox) if bbox else rgba


def _resolve_safe_box(size: tuple[int, int]) -> tuple[Optional[str], tuple[int, int, int, int]]:
    """根据 cover_contract.DUAL_SAFE_ZONES 解析居中安全区 (sx0, sy0, sx1, sy1)。"""
    w, h = int(size[0]), int(size[1])
    for ratio_key, zone in DUAL_SAFE_ZONES.items():
        if tuple(zone["canvas"]) == (w, h):
            return ratio_key, tuple(int(v) for v in zone["safe_box"])
    if w < h and (w / h) < 0.70:
        safe_h = min(h, int(round(w * 4 / 3)))
        sy0 = (h - safe_h) // 2
        return None, (0, sy0, w, sy0 + safe_h)
    if w > h and (w / h) > 1.50:
        safe_w = min(w, int(round(h * 4 / 3)))
        sx0 = (w - safe_w) // 2
        return None, (sx0, 0, sx0 + safe_w, h)
    return None, (0, 0, w, h)


def _paste_with_glow(
    canvas: Image.Image,
    sprite_path: pathlib.Path,
    box_center: tuple[int, int],
    max_w: int,
    max_h: int,
    glow_color: tuple[int, int, int, int],
    safe_box: Optional[tuple[int, int, int, int]] = None,
) -> None:
    with Image.open(sprite_path) as raw:
        sprite = _trim_alpha(raw)
    sprite.thumbnail((max_w, max_h), _LANCZOS)
    sw, sh = sprite.size
    x = int(box_center[0] - sw / 2)
    y = int(box_center[1] - sh / 2)

    if safe_box is not None:
        sx0, sy0, sx1, sy1 = safe_box
        pad = 20
        if sw + 2 * pad <= (sx1 - sx0):
            x = max(sx0 + pad, min(x, sx1 - pad - sw))
        if sh + 2 * pad <= (sy1 - sy0):
            y = max(sy0 + pad, min(y, sy1 - pad - sh))

    glow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    alpha = sprite.getchannel("A")
    colored = Image.new("RGBA", sprite.size, glow_color)
    colored.putalpha(alpha)
    glow_layer.paste(colored, (x, y + 8), colored)
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=18))
    if safe_box is not None:
        sx0, sy0, sx1, sy1 = safe_box
        clipped = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        clipped.paste(glow_layer.crop((sx0, sy0, sx1, sy1)), (sx0, sy0))
        glow_layer = clipped
    canvas.alpha_composite(glow_layer)
    canvas.alpha_composite(sprite, (x, y))


def _render_sticker_cover(
    *,
    output_path: pathlib.Path,
    size: tuple[int, int],
    props: dict,
    theme: dict,
    char_path: Optional[pathlib.Path],
    prop_path: Optional[pathlib.Path],
    allow_web3: bool = False,
) -> pathlib.Path:
    """渲染贴纸风（sticker）双安全区母版封面：奶油纸底+网格全幅通铺 + 核心区严守居中 3:4 / 4:3 安全框。"""
    assert_cover_text_compliant(
        props.get("tagText", ""),
        props.get("hookLine1", ""),
        props.get("hookLine2", ""),
        props.get("takeawayText", ""),
        allow_web3=allow_web3,
    )
    width, height = size
    _, safe_box = _resolve_safe_box(size)
    sx0, sy0, sx1, sy1 = safe_box
    safe_w = sx1 - sx0
    safe_h = sy1 - sy0
    is_landscape = safe_w > safe_h

    cream = theme.get("cream", "#f7f1e3")
    cream_deep = theme.get("creamDeep", "#efe6d2")
    green = theme.get("green", "#29432f")
    tomato = theme.get("tomato", "#c3422c")
    lemon = theme.get("lemon", "#f6d76b")
    lawn = theme.get("lawn", "#b9cd9a")

    canvas = Image.new("RGBA", size, _hex_rgba(cream))

    # 奶油纸底与网格线全幅通铺四边（无黑边/留白边框）
    grid = Image.new("RGBA", size, (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grid)
    for gx in range(0, width, 64):
        gdraw.line([(gx, 0), (gx, height)], fill=_hex_rgba(green, 20), width=1)
    for gy in range(0, height, 64):
        gdraw.line([(0, gy), (width, gy)], fill=_hex_rgba(green, 20), width=1)
    canvas.alpha_composite(grid)

    bg_draw = ImageDraw.Draw(canvas)
    if is_landscape:
        # 16:9 横版双安全区：左侧文字 x: 284..970，右侧贴纸区 x: 990..1636，均收束在 4:3 (x: 240..1680) 内
        right_x0 = sx0 + 750   # 990
        right_x1 = sx1 - 44    # 1636
        bg_draw.rounded_rectangle(
            [right_x0, 64, right_x1, height - 64],
            radius=36,
            fill=_hex_rgba(cream_deep, 235),
            outline=_hex_rgba(green, 55),
            width=3,
        )
        bg_draw.ellipse(
            [right_x0 + 42, int(height * 0.28), right_x1 - 42, height - 104],
            fill=_hex_rgba(lawn, 130),
        )
    else:
        # 9:16 竖版双安全区：所有卡片/贴纸/文字全部锚定在居中 3:4 (y: 240..1680) 内，上下各 240px 纯奶油网格出血
        bg_draw.rounded_rectangle(
            [sx0 + 44, sy0 + int(safe_h * 0.43), sx1 - 44, sy1 - 224],
            radius=36,
            fill=_hex_rgba(lawn, 165),
            outline=_hex_rgba(green, 80),
            width=4,
        )

    # 顶部双色细饰条仅在安全区顶边与画布顶边重合时绘制（16:9 与兼容 3:4），避免污染 9:16 上方 240px 纯出血区
    if sy0 == 0:
        bg_draw.rectangle([(0, 0), (width, 12)], fill=green)
        bg_draw.rectangle([(0, 12), (width, 18)], fill=tomato)

    # 贴入贴纸（严守 safe_box 内）
    if char_path and char_path.is_file():
        if is_landscape:
            _paste_with_glow(
                canvas, char_path,
                box_center=(sx0 + 1046, int(height * 0.57)),  # x=1286 落在 990..1636 内
                max_w=460, max_h=640,
                glow_color=_hex_rgba(green, 65),
                safe_box=safe_box,
            )
        else:
            _paste_with_glow(
                canvas, char_path,
                box_center=(sx0 + int(safe_w * 0.44), sy0 + int(safe_h * 0.64)),
                max_w=int(safe_w * 0.56), max_h=int(safe_h * 0.39),
                glow_color=_hex_rgba(green, 65),
                safe_box=safe_box,
            )

    if prop_path and prop_path.is_file():
        if is_landscape:
            _paste_with_glow(
                canvas, prop_path,
                box_center=(sx1 - 166, int(height * 0.25)),  # x=1514 落在 990..1636 内
                max_w=200, max_h=200,
                glow_color=_hex_rgba(tomato, 70),
                safe_box=safe_box,
            )
        else:
            _paste_with_glow(
                canvas, prop_path,
                box_center=(sx0 + int(safe_w * 0.80), sy0 + int(safe_h * 0.53)),
                max_w=270, max_h=270,
                glow_color=_hex_rgba(tomato, 70),
                safe_box=safe_box,
            )

    draw = ImageDraw.Draw(canvas)
    tag_text = props.get("tagText") or "知识科普"
    line1 = props.get("hookLine1") or ""
    line2 = props.get("hookLine2") or ""
    takeaway = props.get("takeawayText") or ""

    if is_landscape:
        pad_x = sx0 + 44          # 284
        left_max_x = sx0 + 730    # 970
        text_max_w = left_max_x - pad_x  # 686

        tag_font = fit_font(draw, tag_text, text_max_w - 56, start_size=34, min_size=22, stroke_width=0)
        tb = _text_bbox(draw, (0, 0), tag_text, tag_font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        draw.rounded_rectangle([pad_x, 92, pad_x + tw + 56, 92 + th + 30], radius=16, fill=green)
        draw.text((pad_x + 28, 92 + 11), tag_text, font=tag_font, fill=cream)

        f1 = fit_font(draw, line1, text_max_w - 16, start_size=108, min_size=44, stroke_width=10)
        b1 = _text_bbox(draw, (0, 0), line1, f1, 10)
        _draw_text_stroke_shadow(
            draw, (pad_x - b1[0], 210), line1, f1,
            fill=green, stroke_fill="#FFFFFF", stroke_width=10,
            shadow_offset=(0, 8), shadow_color=_hex_rgba(green, 45),
        )

        f2 = fit_font(draw, line2, text_max_w - 16, start_size=104, min_size=44, stroke_width=10)
        b2 = _text_bbox(draw, (0, 0), line2, f2, 10)
        _draw_text_stroke_shadow(
            draw, (pad_x - b2[0], 376), line2, f2,
            fill=tomato, stroke_fill="#FFFFFF", stroke_width=10,
            shadow_offset=(0, 8), shadow_color=_hex_rgba(tomato, 45),
        )

        if takeaway:
            card_y = height - 208
            card_h = 112
            card_w = text_max_w
            draw.rounded_rectangle(
                [pad_x, card_y, pad_x + card_w, card_y + card_h],
                radius=20, fill=green, outline=lemon, width=5,
            )
            draw.rectangle([pad_x + 20, card_y + 22, pad_x + 30, card_y + card_h - 22], fill=lemon)
            tk_font = fit_font(draw, takeaway, card_w - 76, start_size=36, min_size=22, stroke_width=0)
            tk_box = _text_bbox(draw, (0, 0), takeaway, tk_font)
            draw.text(
                (pad_x + 48, card_y + (card_h - (tk_box[3] - tk_box[1])) // 2 - 4),
                takeaway, font=tk_font, fill=cream,
            )
    else:
        text_safe_w = safe_w - 112
        tag_font = fit_font(draw, tag_text, text_safe_w - 60, start_size=36, min_size=22, stroke_width=0)
        tb = _text_bbox(draw, (0, 0), tag_text, tag_font)
        pw = (tb[2] - tb[0]) + 60
        ph = (tb[3] - tb[1]) + 30
        px = sx0 + (safe_w - pw) // 2
        tag_y = sy0 + 76
        draw.rounded_rectangle([px, tag_y, px + pw, tag_y + ph], radius=16, fill=green)
        draw.text((px + 30, tag_y + 11), tag_text, font=tag_font, fill=cream)

        f1 = fit_font(draw, line1, text_safe_w, start_size=122, min_size=48, stroke_width=10)
        b1 = _text_bbox(draw, (0, 0), line1, f1, 10)
        _draw_text_stroke_shadow(
            draw, (sx0 + (safe_w - (b1[2] - b1[0])) // 2 - b1[0], sy0 + 182), line1, f1,
            fill=green, stroke_fill="#FFFFFF", stroke_width=10,
            shadow_offset=(0, 8), shadow_color=_hex_rgba(green, 45),
        )

        f2 = fit_font(draw, line2, text_safe_w, start_size=116, min_size=46, stroke_width=10)
        b2 = _text_bbox(draw, (0, 0), line2, f2, 10)
        _draw_text_stroke_shadow(
            draw, (sx0 + (safe_w - (b2[2] - b2[0])) // 2 - b2[0], sy0 + 342), line2, f2,
            fill=tomato, stroke_fill="#FFFFFF", stroke_width=10,
            shadow_offset=(0, 8), shadow_color=_hex_rgba(tomato, 45),
        )

        if takeaway:
            card_x = sx0 + 52
            card_y = sy1 - 190
            card_h = 112
            draw.rounded_rectangle(
                [card_x, card_y, sx1 - 52, card_y + card_h],
                radius=22, fill=green, outline=lemon, width=5,
            )
            tk_font = fit_font(draw, takeaway, text_safe_w - 64, start_size=40, min_size=24, stroke_width=0)
            tk_box = _text_bbox(draw, (0, 0), takeaway, tk_font)
            draw.text(
                (sx0 + (safe_w - (tk_box[2] - tk_box[0])) // 2, card_y + (card_h - (tk_box[3] - tk_box[1])) // 2 - 4),
                takeaway, font=tk_font, fill=cream,
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(str(output_path), format="PNG", optimize=True)
    return output_path


def render_safezone_qa_image(
    cover_path: pathlib.Path,
    safe_box: tuple[int, int, int, int],
    qa_output_path: pathlib.Path,
    safe_ratio_label: str = "3:4",
) -> pathlib.Path:
    """在成品封面上叠加半透明红色出血区遮罩与亮黄色安全区线框，供视觉自检。"""
    with Image.open(cover_path) as im:
        canvas = im.convert("RGBA")
    w, h = canvas.size
    sx0, sy0, sx1, sy1 = [int(v) for v in safe_box]

    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    bleed_tint = (220, 38, 38, 92)
    if sy0 > 0:
        odraw.rectangle([0, 0, w, sy0], fill=bleed_tint)
    if sy1 < h:
        odraw.rectangle([0, sy1, w, h], fill=bleed_tint)
    if sx0 > 0:
        odraw.rectangle([0, sy0, sx0, sy1], fill=bleed_tint)
    if sx1 < w:
        odraw.rectangle([sx1, sy0, w, sy1], fill=bleed_tint)

    bx0 = max(3, sx0)
    by0 = max(3, sy0)
    bx1 = min(w - 4, sx1 - 1)
    by1 = min(h - 4, sy1 - 1)
    odraw.rectangle([bx0 - 2, by0 - 2, bx1 + 2, by1 + 2], outline=(0, 0, 0, 210), width=10)
    odraw.rectangle([bx0, by0, bx1, by1], outline=(255, 230, 0, 255), width=6)

    badge_font = load_font(24)
    badge_text = f"SAFE {safe_ratio_label} [{sx0},{sy0}..{sx1},{sy1}]"
    tb = _text_bbox(odraw, (0, 0), badge_text, badge_font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    tag_x = min(max(12, sx0 + 12), max(12, w - tw - 32))
    tag_y = max(12, sy0 - th - 26) if sy0 >= th + 32 else min(h - th - 26, sy0 + 14)
    odraw.rounded_rectangle([tag_x, tag_y, tag_x + tw + 22, tag_y + th + 16], radius=8, fill=(0, 0, 0, 215), outline=(255, 230, 0, 255), width=2)
    odraw.text((tag_x + 11, tag_y + 6), badge_text, font=badge_font, fill=(255, 230, 0, 255))

    qa_output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.alpha_composite(canvas, overlay).convert("RGB").save(str(qa_output_path), format="PNG")
    return qa_output_path


def emit_safezone_crop(
    cover_path: pathlib.Path,
    safe_box: tuple[int, int, int, int],
    crop_output_path: pathlib.Path,
) -> pathlib.Path:
    """从双安全区母版无损居中裁切出小画幅兼容封面（3:4 或 4:3）。"""
    crop_output_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(cover_path) as im:
        cropped = im.convert("RGB").crop(tuple(int(v) for v in safe_box))
    cropped.save(str(crop_output_path), format="PNG", optimize=True)
    return crop_output_path


def default_segments(duration: float) -> list[tuple[float, float]]:
    if duration <= 12:
        return [(0.5, max(1.0, duration - 0.5))]
    span = min(4.0, duration * 0.12)
    return [
        (1.0, 1.0 + span),
        (round(duration * 0.42, 2), round(duration * 0.42 + span, 2)),
        (round(max(1.0, duration - span - 1.0), 2), round(duration - 1.0, 2)),
    ]


def _load_segment_frames_from_video(
    film: pathlib.Path, a: float, b: float, target_fps: int, scale: float
) -> list[Image.Image]:
    span = max(0.1, b - a)
    with tempfile.TemporaryDirectory() as tmpdir:
        out_pat = str(pathlib.Path(tmpdir) / "seg_%05d.png")
        p = subprocess.run(
            [
                "ffmpeg", "-v", "error", "-y",
                "-ss", f"{a:.3f}", "-t", f"{span:.3f}", "-i", str(film),
                "-vf", f"fps={target_fps}", out_pat,
            ],
            capture_output=True, text=True,
        )
        if p.returncode != 0:
            raise SystemExit(f"从成片抽取预览片段失败 ({a:.2f}-{b:.2f}s): {p.stderr.strip()}")
        imgs: list[Image.Image] = []
        for png in sorted(pathlib.Path(tmpdir).glob("seg_*.png")):
            with Image.open(png) as raw:
                img = raw.convert("RGB")
                imgs.append(img.resize((int(img.width * scale), int(img.height * scale)), _LANCZOS))
        return imgs


def build_preview_gif(cfg: dict, film: pathlib.Path) -> Optional[pathlib.Path]:
    tl_path = OUT / "timeline.json"
    use_cached_frames = FRAMES.exists() and any(FRAMES.glob("f*.png"))
    if not tl_path.is_file() or (not use_cached_frames and not film.is_file()):
        print("跳过 preview.gif：尚未生成 timeline.json 或成片 MP4（仅输出双规格封面与文案包）。")
        return None

    tl = json.loads(tl_path.read_text(encoding="utf-8"))
    fps = tl["fps"]
    duration = tl["duration"]
    preview_cfg = cfg.get("preview", {})
    raw_segs = preview_cfg.get("segments") or default_segments(duration)
    segments = [(max(0.0, float(a)), min(duration, float(b))) for a, b in raw_segs if b > a]
    target_fps = int(preview_cfg.get("fps", 12))
    scale = float(preview_cfg.get("scale", 0.30))

    frames: list[Image.Image] = []
    durs: list[int] = []
    step = max(1, int(round(fps / target_fps)))
    for (a, b) in segments:
        if use_cached_frames:
            i0, i1 = int(a * fps), int(b * fps)
            for i in range(i0, i1, step):
                p = FRAMES / f"f{i:05d}.png"
                if not p.exists():
                    continue
                with Image.open(p) as raw:
                    img = raw.convert("RGB")
                    frames.append(img.resize((int(img.width * scale), int(img.height * scale)), _LANCZOS))
                durs.append(int(round(1000 / target_fps)))
        else:
            seg_imgs = _load_segment_frames_from_video(film, a, b, target_fps, scale)
            frames.extend(seg_imgs)
            durs.extend([int(round(1000 / target_fps))] * len(seg_imgs))

    if not frames:
        print("跳过 preview.gif：未能提取有效预览帧。")
        return None

    gif = OUT / "preview.gif"
    frames[0].save(
        gif, save_all=True, append_images=frames[1:],
        duration=durs, loop=0, optimize=True, disposal=2,
    )
    size_mb = gif.stat().st_size / 1e6
    print(f"预览 GIF: {gif}  {frames[0].width}x{frames[0].height}  "
          f"{len(frames)} 帧  {sum(durs)/1000:.1f}s  {size_mb:.2f} MB")
    return gif


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="按视频模板风格一对一生成 9:16（兼容 3:4）与 16:9（兼容 4:3）双安全区封面、预览 GIF 与可选发布文案包")
    parser.add_argument("--style", default="auto", choices=("auto", *COVER_STYLES), help="封面视觉风格（统一 sticker 彩色贴纸风）")
    parser.add_argument("--tag", default=None, help="自定义顶部标签")
    parser.add_argument("--line1", default=None, help="自定义主标题第一行")
    parser.add_argument("--line2", default=None, help="自定义主标题第二行")
    parser.add_argument("--takeaway", default=None, help="自定义底部结论条")
    parser.add_argument("--char", default=None, help="自定义 sticker 角色透明图路径")
    parser.add_argument("--prop", default=None, help="自定义 sticker 道具透明图路径")
    parser.add_argument("--skip-gif", action="store_true", help="跳过 preview.gif 生成")
    parser.add_argument("--skip-package", action="store_true", help="跳过发布文案包生成")
    parser.add_argument("--allow-web3", action="store_true", help="海外发布或特例场景允许封面出现 Web3 字样")
    parser.add_argument("--qa-safezone", action="store_true", help="输出带红罩+黄框安全区标注的 QA 检视图 (qa_vertical_safezone.png / qa_horizontal_safezone.png)")
    parser.add_argument("--emit-crops", action="store_true", help="按需无损居中裁切另存小画幅副本 (cover_3_4.png / cover_4_3.png)")
    args = parser.parse_args(argv)

    cfg = load_episode(ROOT)
    style = "sticker"

    lines = load_episode_narration(ROOT)
    props = build_cover_props(lines, cfg, style=style)
    # 剧集根目录若提供 cover_props.json，则作为默认封面文案（CLI 参数仍可覆盖）
    preset_path = ROOT / "cover_props.json"
    if preset_path.is_file():
        try:
            preset = json.loads(preset_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            preset = {}
        if isinstance(preset, dict):
            for key in ("tagText", "hookLine1", "hookLine2", "takeawayText"):
                if isinstance(preset.get(key), str) and preset[key]:
                    props[key] = preset[key]
    for k, v in (
        ("tagText", args.tag),
        ("hookLine1", args.line1),
        ("hookLine2", args.line2),
        ("takeawayText", args.takeaway),
    ):
        if v:
            props[k] = v

    OUT.mkdir(parents=True, exist_ok=True)
    theme = cfg.get("theme", {})

    char_file = pathlib.Path(args.char).resolve() if args.char else _pick_sticker_asset("character")
    prop_file = pathlib.Path(args.prop).resolve() if args.prop else _pick_sticker_asset("prop")
    props["characterAsset"] = str(char_file) if char_file else None
    props["propAsset"] = str(prop_file) if prop_file else None
    for key in ("9_16", "16_9"):
        ratio_key = key.replace("_", ":")
        out_png = OUT / f"cover_{key}.png"
        _render_sticker_cover(
            output_path=out_png, size=COVER_SIZES[key],
            props=props, theme=theme, char_path=char_file, prop_path=prop_file,
            allow_web3=args.allow_web3,
        )
        print(f"封面({ratio_key}) [{style}]: {out_png}")
        zone = DUAL_SAFE_ZONES.get(ratio_key)
        if zone:
            safe_box = tuple(int(v) for v in zone["safe_box"])
            if args.qa_safezone:
                qa_path = render_safezone_qa_image(
                    out_png,
                    safe_box=safe_box,
                    qa_output_path=OUT / zone["qa_filename"],
                    safe_ratio_label=zone["safe_ratio"],
                )
                print(f"安全区QA({ratio_key}): {qa_path}")
            if args.emit_crops:
                crop_path = emit_safezone_crop(
                    out_png,
                    safe_box=safe_box,
                    crop_output_path=OUT / zone["crop_filename"],
                )
                print(f"无损裁切({zone['safe_ratio']}): {crop_path}")

    props_path = OUT / "cover_props.json"
    props_path.write_text(json.dumps(props, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"封面配置: {props_path}")

    if not args.skip_gif:
        film = OUT / cfg.get("outputName", "output.mp4")
        build_preview_gif(cfg, film)

    if not args.skip_package:
        if _social_package is not None:
            _social_package.generate_episode_package(ROOT, allow_web3=args.allow_web3)
        else:
            print(
                "INFO 未检测到可选技能 social-publish-pack（social_package.py），"
                "已跳过 out/发布文案包.md 生成；如需该产物请安装技能或设置 SOCIAL_PUBLISH_PACK_SKILL_DIR。"
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
