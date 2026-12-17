#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Standalone open-source hygiene tests.

Covers:
  * bundled `sticker_kit` roundtrip (split / clean / gen index) on a synthetic Pillow sheet;
  * `make_cover.py` rendering both cover sizes with an empty HOME (no ~/.agents, no assets/fonts);
  * `doctor.py` exit code 0 with an empty HOME;
  * repo-wide scan for leaked private strings.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys

from PIL import Image, ImageDraw

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
TOOLS_DIR = SCRIPTS_DIR / "tools"
LIB_DIR = SCRIPTS_DIR / "lib"
for _p in (TOOLS_DIR, LIB_DIR, SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import sticker_kit  # noqa: E402


# --------------------------------------------------------------------------- #
# 1. 内置 sticker_kit 独立闭环（零 ~/.agents 依赖）
# --------------------------------------------------------------------------- #


def _make_sheet(path: pathlib.Path, size=(300, 120)) -> None:
    """合成一张两格透明素材板（白刀模边 + 彩色主体），全部为程序化几何形状。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    for x0, color in ((20, (195, 66, 44, 255)), (190, (41, 67, 47, 255))):
        draw.rounded_rectangle([x0 - 8, 26, x0 + 98, 102], radius=16, fill=(250, 248, 242, 255))
        draw.rounded_rectangle([x0, 34, x0 + 90, 94], radius=10, fill=color)
    im.save(path, "PNG")


def test_sticker_kit_roundtrip_split_clean_gen_index(tmp_path):
    ep = tmp_path / "ep"
    sheet_path = ep / "assets" / "stickers" / "sheets" / "demo.png"
    _make_sheet(sheet_path)
    (ep / "episode.json").write_text(
        json.dumps({"template": "sticker", "title": "测试", "stickers": {"demo": ["first", "second"]}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (ep / "project" / "js").mkdir(parents=True)

    with Image.open(sheet_path) as raw:
        im = raw.convert("RGBA")
        blocks = sticker_kit.split_by_projection(im, im.width, im.height, 2)
    assert len(blocks) == 2
    assert blocks[0][0] == 0 and blocks[1][1] == 300
    assert blocks[0][1] == blocks[1][0]

    def load_fn():
        return json.loads((ep / "episode.json").read_text(encoding="utf-8"))

    assert sticker_kit.run_split(ep, ["--force"], load_episode_fn=load_fn, guard_props_grid=False) == 0
    manifest_path = ep / "out" / "stickers.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    tiles = manifest["sheets"]["demo"]["tiles"]
    assert len(tiles) == 2
    for tile in tiles:
        assert (ep / tile["file"]).is_file()
        assert tile["size"][0] > 0 and tile["size"][1] > 0

    # clean：对首张切片注入与主体不相连的孤立像素块，应被清除并收紧裁切框
    tile_path = ep / tiles[0]["file"]
    with Image.open(tile_path) as raw:
        tile_im = raw.convert("RGBA")
    original_w, original_h = tile_im.size
    for xy in ((1, 1), (2, 1), (1, 2)):
        tile_im.putpixel(xy, (10, 20, 200, 255))
    tile_im.save(tile_path, "PNG")

    assert sticker_kit.run_clean(ep, erase_islands=True) == 0
    cleaned_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cleaned_tile = cleaned_manifest["sheets"]["demo"]["tiles"][0]
    assert cleaned_tile.get("cleaned") is True
    assert cleaned_tile.get("removedPixels", 0) >= 3
    with Image.open(tile_path) as cleaned:
        assert cleaned.width <= original_w and cleaned.height <= original_h
        assert cleaned.width < original_w
        assert cleaned.getpixel((0, 0))[3] == 0

    assert sticker_kit.run_gen_index(ep, [], load_episode_fn=load_fn, guard_props_grid=False) == 0
    js = (ep / "project" / "js" / "sticker-size.js").read_text(encoding="utf-8")
    assert "first: { w:" in js
    assert "second: { w:" in js


def test_gen_index_creates_missing_project_js_dir(tmp_path):
    """回归：project/js/ 尚未创建时 run_gen_index 必须自动建目录而非 FileNotFoundError。"""
    ep = tmp_path / "ep_no_js"
    (ep / "out").mkdir(parents=True)
    (ep / "out" / "stickers.json").write_text(
        json.dumps(
            {"sheets": {"demo": {"tiles": [{"size": [40, 30], "file": "assets/stickers/demo_1.png"}]}}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    assert not (ep / "project" / "js").exists()

    def load_fn():
        return {"stickers": {"demo": ["first"]}}

    assert sticker_kit.run_gen_index(ep, [], load_episode_fn=load_fn, guard_props_grid=False) == 0
    out_js = ep / "project" / "js" / "sticker-size.js"
    assert out_js.is_file()
    assert "first: { w: 40, h: 30," in out_js.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# 2. make_cover 在空 HOME 下渲染双规格封面（零 ~/.agents、零 assets/fonts）
# --------------------------------------------------------------------------- #


def _isolated_env(home_dir: pathlib.Path) -> dict[str, str]:
    env = os.environ.copy()
    env["HOME"] = str(home_dir)
    env["USERPROFILE"] = str(home_dir)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    for key in (
        "BIQIAOBAO_COVER_GENERATOR_DIR",
        "BIQIAOBAO_SCRIPT_WRITER_DIR",
        "SOCIAL_PUBLISH_PACK_SKILL_DIR",
        "CN_SOCIAL_PACKAGE_SKILL_DIR",
        "VOICE_CLONE_TTS_SKILL_DIR",
        "HYPERFRAMES_RENDER_VERIFY_DIR",
    ):
        env.pop(key, None)
    return env


def test_make_cover_renders_both_sizes_with_empty_home(tmp_path):
    home = tmp_path / "empty_home"
    home.mkdir()
    ep = tmp_path / "demo_ep"
    (ep / "assets").mkdir(parents=True)
    (ep / "episode.json").write_text(
        json.dumps({"template": "sticker", "title": "复利是怎么悄悄滚大的", "topLabel": "知识小实验"}, ensure_ascii=False),
        encoding="utf-8",
    )
    (ep / "assets" / "narration.txt").write_text(
        "每天多攒一点，十年多赚六万三。\n看懂复利底层机制。\n", encoding="utf-8"
    )

    env = _isolated_env(home)
    env["EPISODE_DIR"] = str(ep)
    proc = subprocess.run(
        [
            sys.executable, str(TOOLS_DIR / "make_cover.py"),
            "--tag", "知识小实验",
            "--line1", "每天多攒一点",
            "--line2", "十年多赚六万三",
            "--takeaway", "看懂复利底层机制",
            "--skip-gif",
        ],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr

    with Image.open(ep / "out" / "cover_9_16.png") as im_v:
        assert im_v.size == (1080, 1920)
    with Image.open(ep / "out" / "cover_16_9.png") as im_h:
        assert im_h.size == (1920, 1080)

    props = json.loads((ep / "out" / "cover_props.json").read_text(encoding="utf-8"))
    assert props["tagText"] == "知识小实验"
    assert props["hookLine1"] == "每天多攒一点"
    assert props["hookLine2"] == "十年多赚六万三"
    assert props["takeawayText"] == "看懂复利底层机制"
    # 未安装 social-publish-pack 时必须优雅跳过，不报错、不产出文案包
    assert not (ep / "out" / "发布文案包.md").exists()


def test_minimal_demo_cover_props_are_compliant():
    props = json.loads((REPO_ROOT / "examples" / "minimal-demo" / "cover_props.json").read_text(encoding="utf-8"))
    assert props["tagText"] == "知识小实验"
    assert props["hookLine1"] == "每天多攒一点"
    assert props["hookLine2"] == "十年多赚六万三"
    assert props["takeawayText"] == "看懂复利底层机制"
    mc_contract = __import__("_cover_contract_fallback")
    mc_contract.assert_cover_text_compliant(
        props["tagText"], props["hookLine1"], props["hookLine2"], props["takeawayText"]
    )


# --------------------------------------------------------------------------- #
# 3. doctor.py 在空 HOME 环境下退出码 0
# --------------------------------------------------------------------------- #


def test_doctor_returns_zero_with_empty_home(tmp_path):
    home = tmp_path / "empty_home"
    home.mkdir()
    env = _isolated_env(home)
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "doctor.py")],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "OK" in proc.stdout
    assert "OPTIONAL" in proc.stdout


# --------------------------------------------------------------------------- #
# 4. 通用泄漏扫描（只含通用规则，不在源码里写任何个人信息）
# --------------------------------------------------------------------------- #

_LEAK_PATTERNS = (
    # 真实 Windows / macOS / Linux 用户目录（示例占位名 example/demo/user/name 放行）
    re.compile(r"[A-Za-z]:\\Users\\(?!example|demo|user|name|<)[^\\\s\"']+", re.IGNORECASE),
    re.compile(r"/Users/(?!example|demo|user|name|<)[A-Za-z0-9._-]+/"),
    re.compile(r"/home/(?!example|demo|user|name|<)[A-Za-z0-9._-]+/"),
    # 常见密钥 / 令牌格式
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)

_SKIP_TOP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "output",
    "raw",
    "out",
    ".claude",
    ".codex",
    ".pytest_cache",
    "debug",
}
_SKIP_ANY_PARTS = {"__pycache__", ".pytest_cache", "node_modules", ".venv"}
_BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".woff2", ".otf", ".ttf", ".ttc",
    ".wav", ".mp3", ".mp4", ".pyc",
}


def test_no_private_strings_leaked_in_repo():
    hits: list[str] = []
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(REPO_ROOT)
        parts = rel.parts
        if not parts:
            continue
        if parts[0] in _SKIP_TOP_DIRS or any(p in _SKIP_ANY_PARTS for p in parts[:-1]):
            continue
        if path.suffix.lower() in _BINARY_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for pattern in _LEAK_PATTERNS:
            match = pattern.search(text)
            if match:
                hits.append(f"{rel.as_posix()}: {pattern.pattern[:40]!r}")
    assert hits == [], "检测到私有信息泄漏:\n" + "\n".join(hits)
