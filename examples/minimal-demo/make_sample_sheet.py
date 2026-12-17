#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成原创几何贴纸样张（程序化绘制、零版权），用于跑通 split / clean / gen_index 贴纸管线。

用法：
  python examples/minimal-demo/make_sample_sheet.py [输出路径]
默认写入：output/2026-01-01-compound-interest/assets/stickers/sheets/demo.png
"""
from __future__ import annotations

import pathlib
import sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

from PIL import Image, ImageDraw


def make_sheet(path: pathlib.Path, size: tuple[int, int] = (300, 120)) -> pathlib.Path:
    """绘制一张含两格「白刀模边 + 彩色主体」的透明素材板。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    for x0, color in ((20, (195, 66, 44, 255)), (190, (41, 67, 47, 255))):
        draw.rounded_rectangle([x0 - 8, 26, x0 + 98, 102], radius=16, fill=(250, 248, 242, 255))
        draw.rounded_rectangle([x0, 34, x0 + 90, 94], radius=10, fill=color)
    im.save(path, "PNG")
    return path


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    out = (
        pathlib.Path(args[0])
        if args
        else pathlib.Path("output/2026-01-01-compound-interest/assets/stickers/sheets/demo.png")
    )
    saved = make_sheet(out)
    print(f"已生成几何贴纸样张: {saved}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
