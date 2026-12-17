#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""把生成的角色/道具素材板拆成独立透明 PNG，并记录真实裁切坐标。

核心算法位于仓库内置的 ``scripts/lib/sticker_kit.py``。

规则：
  * 只按透明通道做列投影切分，不做抠图、不做描边重绘；
  * 刀模白边保留在原图内，不做二次加边；
  * 每格输出保留原始 RGBA 像素，仅在四周收紧到内容外接框 + 统一内边距；
  * 不覆盖已存在文件，除非加 --force。

输出：
  assets/stickers/split/<sheet>_<n>.png
  out/stickers.json   （格位、尺寸、裁切框、alpha 统计）

根目录由 ``episode_config.resolve_episode_root(fallback_file=__file__)`` 解析
（读 ``EPISODE_DIR``）；JSON 用 ``dumps_compact_json`` 落盘。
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

from episode_config import (  # noqa: E402
    dumps_compact_json,
    load_episode,
    resolve_episode_root,
)
import sticker_kit  # noqa: E402
from sticker_kit import (  # noqa: E402
    ALPHA_THRESHOLD,
    PAD,
    column_has_alpha,
    column_profile,
    components,
    content_components,
    expand_to_edge,
    find_runs,
    group_components,
    row_has_alpha,
    split_by_projection,
    tight_box,
)

ROOT = resolve_episode_root(fallback_file=__file__)
SRC_DIRS = [
    ROOT / "assets" / "stickers" / "sheets",
    ROOT / "assets" / "stickers",
]
OUT_DIR = ROOT / "assets" / "stickers" / "split"


def load_sheet(name):
    """在 SRC_DIRS 里按 .png / .webp 顺序查找素材板（保持原单参签名）。"""
    return sticker_kit.load_sheet(name, SRC_DIRS)


def discover_sheets(stickers_cfg: dict) -> list[str]:
    """收集已配置素材板 + sheets/ 目录下的额外素材板（保持原单参签名）。"""
    return sticker_kit.discover_sheets(stickers_cfg, ROOT)


def main() -> int:
    return sticker_kit.run_split(
        ROOT,
        sys.argv[1:],
        load_episode_fn=load_episode,
        guard_props_grid=False,
        dumps=dumps_compact_json,
    )


if __name__ == "__main__":
    sys.exit(main())
