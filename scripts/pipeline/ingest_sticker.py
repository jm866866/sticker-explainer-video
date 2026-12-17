#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""将纯白底 RGB 生图（JPG/PNG）转为带均匀白色刀模边的透明 RGBA PNG，并生成双底色自检图。

核心算法位于仓库内置的 ``scripts/lib/sticker_kit.py``。

用法：
  python scripts/pipeline/ingest_sticker.py --input raw.jpg --out output/.../assets/stickers/sheets/props_x.png
  python scripts/pipeline/ingest_sticker.py --input raw.jpg --out out.png --border 10 --inspect assets/_inspect/props_x.png

默认双底色自检图目录为 ``assets/_inspect/``。
"""
from __future__ import annotations

import argparse
import pathlib
import sys
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

_PIPELINE_DIR = Path(__file__).resolve().parent
for _lib_cand in (_PIPELINE_DIR.parent / "lib", _PIPELINE_DIR / "lib"):
    if _lib_cand.is_dir() and str(_lib_cand) not in sys.path:
        sys.path.insert(0, str(_lib_cand))

import sticker_kit  # noqa: E402
from sticker_kit import (  # noqa: E402
    is_bg_candidate,
    make_dual_inspect,
    remove_white_bg_with_diecut,
)

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent

# 默认双底色自检图目录
DEFAULT_INSPECT_DIR = ROOT / "assets" / "_inspect"


def main() -> int:
    ap = argparse.ArgumentParser(description="白底贴纸生图转透明 PNG + 双底色自检")
    ap.add_argument("--input", required=True, help="输入图片路径（JPG/PNG）")
    ap.add_argument("--out", required=True, help="输出透明 PNG 路径")
    ap.add_argument("--border", type=int, default=10, help="白色刀模边半径（像素，默认 10）")
    ap.add_argument("--white-min", type=int, default=220, help="外背景最低通道阈值（默认 220）")
    ap.add_argument("--inspect", default=None, help="双底色自检图输出路径（默认写入 assets/_inspect/）")
    args = ap.parse_args()

    return sticker_kit.run_ingest(
        input_path=pathlib.Path(args.input),
        out_path=pathlib.Path(args.out),
        border=args.border,
        white_min=args.white_min,
        inspect_path=pathlib.Path(args.inspect) if args.inspect else None,
        default_inspect_dir=DEFAULT_INSPECT_DIR,
    )


if __name__ == "__main__":
    sys.exit(main())
