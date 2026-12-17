#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""从 out/stickers.json 生成前端用的贴纸尺寸表 project/js/sticker-size.js。

核心算法位于仓库内置的 ``scripts/lib/sticker_kit.py``。

尺寸直接取自实际切分结果，渲染时按真实宽高比摆放，避免拉伸变形。
``main()`` 保持无参签名。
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

from episode_config import load_episode, resolve_episode_root  # noqa: E402
import sticker_kit  # noqa: E402

ROOT = resolve_episode_root(fallback_file=__file__)


def main() -> int:
    return sticker_kit.run_gen_index(
        ROOT,
        sys.argv[1:],
        load_episode_fn=load_episode,
        guard_props_grid=False,
    )


if __name__ == "__main__":
    sys.exit(main())
