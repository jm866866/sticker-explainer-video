#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""清理已切好的贴纸格子：只保留与主体相连的像素，抹掉相邻贴纸留下的残片。

核心算法位于仓库内置的 ``scripts/lib/sticker_kit.py``（启用 ``erase_islands=True``）。

做法（每张已切好的 PNG）：
  1. 求「彩色内容」连通域（近白像素不算），取面积最大的作为主体；
  2. 在 alpha 通道上求连通域，找出与主体有重叠的那些，保留；
  3. 其余 alpha 一律置 0，并重新收紧外接框；
  4. 追加「贴切边孤悬小块」擦除，清理与主体白边相连的相邻贴纸残片。

被抹掉的是别的贴纸的白边与边角，不涉及主体本身；处理后重新写回同名文件，
并同步更新 out/stickers.json 里的尺寸与透明度统计。
"""
from __future__ import annotations

import sys
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))
for _lib_cand in (_TOOLS_DIR.parent / "lib", _TOOLS_DIR / "lib"):
    if _lib_cand.is_dir() and str(_lib_cand) not in sys.path:
        sys.path.insert(0, str(_lib_cand))

from episode_config import dumps_compact_json, resolve_episode_root  # noqa: E402
import sticker_kit  # noqa: E402
from sticker_kit import (  # noqa: E402
    ALPHA_THRESHOLD,
    erase_border_islands,
    label,
)

ROOT = resolve_episode_root(fallback_file=__file__)
SPLIT = ROOT / "assets" / "stickers" / "split"


def clean(path):
    """清理单张贴纸（保持原单参签名；启用贴边孤悬小块擦除）。"""
    return sticker_kit.clean(path, erase_islands=True)


def main() -> int:
    return sticker_kit.run_clean(
        ROOT,
        erase_islands=True,
        dumps=dumps_compact_json,
    )


if __name__ == "__main__":
    sys.exit(main())
