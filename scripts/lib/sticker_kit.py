#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
sticker_kit.py - 贴纸管线 4 脚本统一核心库
==========================================

集中实现贴纸素材处理的 4 个步骤，供仓库内的薄桥接脚本调用：

    split_stickers.py     素材板 → 独立透明 PNG + 真实裁切坐标
    ingest_sticker.py     白底生图 → 带白刀模边的透明 RGBA PNG + 双底色自检图
    clean_stickers.py     清理已切好的贴纸格子（只保留与主体相连的像素）
    gen_sticker_index.py  out/stickers.json → project/js/sticker-size.js

设计原则：
  * 算法与流程集中在本模块，根目录解析器与 JSON 序列化器由调用方注入；
  * 本模块不反向 import 任何业务脚本（零耦合，可独立做单元测试）。

可注入钩子：
  * ``load_episode_fn``：无参函数，返回当前剧集的 episode.json 字典；
  * ``dumps``：JSON 序列化器（默认 ``json.dumps(indent=2)``，可注入紧凑格式）；
  * ``guard_props_grid``：可选的网格道具板互斥守卫开关。
"""

from __future__ import annotations

import json
import pathlib
import sys
from collections import deque
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageFilter

__all__ = [
    # 常量
    'PAD',
    'ALPHA_THRESHOLD',
    'WHITE_R_MIN',
    'WHITE_G_MIN',
    'WHITE_B_MIN',
    'INGEST_DEFAULT_BORDER',
    'INGEST_DEFAULT_WHITE_MIN',
    'INGEST_DEFAULT_SAT_MAX',
    # split
    'load_sheet',
    'column_profile',
    'find_runs',
    'content_components',
    'split_by_projection',
    'expand_to_edge',
    'column_has_alpha',
    'row_has_alpha',
    'components',
    'group_components',
    'tight_box',
    'discover_sheets',
    'guard_props_grid_conflict',
    'run_split',
    # ingest
    'is_bg_candidate',
    'remove_white_bg_with_diecut',
    'make_dual_inspect',
    'run_ingest',
    # clean
    'label',
    'erase_border_islands',
    'clean',
    'run_clean',
    # gen index
    'run_gen_index',
]

# ---------------------------------------------------------------------------
# 共享常量
# ---------------------------------------------------------------------------
PAD = 8
ALPHA_THRESHOLD = 24

# 近白判定阈值（刀模边 / 高光不算「彩色内容」）
WHITE_R_MIN = 244
WHITE_G_MIN = 241
WHITE_B_MIN = 236

# ingest_sticker 默认参数
INGEST_DEFAULT_BORDER = 10
INGEST_DEFAULT_WHITE_MIN = 220
INGEST_DEFAULT_SAT_MAX = 16

# 可注入的钩子类型
RootResolver = Callable[[], pathlib.Path]
JsonDumper = Callable[[Any], str]


def _default_json_dumps(obj: Any) -> str:
    """默认 JSON 落盘：indent=2，末尾不带换行。"""
    return json.dumps(obj, ensure_ascii=False, indent=2)


def _is_near_white(r: int, g: int, b: int) -> bool:
    return r > WHITE_R_MIN and g > WHITE_G_MIN and b > WHITE_B_MIN


# ===========================================================================
# 1. split_stickers —— 素材板 → 独立透明 PNG + 真实裁切坐标
# ===========================================================================
def load_sheet(name: str, src_dirs: Sequence[pathlib.Path]) -> Optional[pathlib.Path]:
    """在候选目录里按 ``.png`` / ``.webp`` 顺序查找素材板。"""
    for d in src_dirs:
        for ext in ('.png', '.webp'):
            p = d / f'{name}{ext}'
            if p.exists():
                return p
    return None


def column_profile(alpha, w: int, h: int) -> List[int]:
    cols = [0] * w
    for x in range(w):
        s = 0
        for y in range(0, h, 2):
            if alpha[x, y] > ALPHA_THRESHOLD:
                s += 1
        cols[x] = s
    return cols


def find_runs(cols: Sequence[int]) -> List[Tuple[int, int]]:
    runs: List[Tuple[int, int]] = []
    start = None
    for x, v in enumerate(cols):
        if v > 0 and start is None:
            start = x
        elif v == 0 and start is not None:
            runs.append((start, x))
            start = None
    if start is not None:
        runs.append((start, len(cols)))
    return runs


def content_components(im: Image.Image, w: int, h: int) -> List[List[int]]:
    """按「彩色内容」而非全 alpha 求连通块。

    关键：相邻贴纸的白刀模边常常互相接触，用全 alpha 求连通域会把两张粘成一格。
    白边是接近纯白的像素，彩色内容不是，因此先排除近白像素再求连通域，
    每张贴纸的彩色主体就彼此独立。之后再用原 alpha 向外收回白边。
    """
    px = im.load()
    step = 2
    gw, gh = (w + step - 1) // step, (h + step - 1) // step
    mask = bytearray(gw * gh)
    for gy in range(gh):
        y = min(gy * step, h - 1)
        for gx in range(gw):
            x = min(gx * step, w - 1)
            r, g, b, a = px[x, y]
            if a <= ALPHA_THRESHOLD:
                continue
            # 近白像素（刀模边与高光）不算内容
            if _is_near_white(r, g, b):
                continue
            mask[gy * gw + gx] = 1
    seen = bytearray(gw * gh)
    comps: List[List[int]] = []
    for gy in range(gh):
        for gx in range(gw):
            idx = gy * gw + gx
            if not mask[idx] or seen[idx]:
                continue
            stack = [(gx, gy)]
            seen[idx] = 1
            minx, maxx, miny, maxy, area = gx, gx, gy, gy, 0
            while stack:
                cx, cy = stack.pop()
                area += 1
                if cx < minx:
                    minx = cx
                if cx > maxx:
                    maxx = cx
                if cy < miny:
                    miny = cy
                if cy > maxy:
                    maxy = cy
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < gw and 0 <= ny < gh:
                        ni = ny * gw + nx
                        if mask[ni] and not seen[ni]:
                            seen[ni] = 1
                            stack.append((nx, ny))
            if area >= 150:
                comps.append([minx * step, miny * step,
                              min((maxx + 1) * step, w), min((maxy + 1) * step, h)])
    return comps


def split_by_projection(im: Image.Image, w: int, h: int, n: int) -> List[List[int]]:
    """按「彩色内容」的列投影切分。

    1. 每列统计非白、非透明像素数量，得到内容投影；
    2. 投影为 0 的列是真实间隙，切出候选块；
    3. 若候选块数量少于 n，说明有相邻贴纸的彩色区域相接，
       则在最宽的那一块内部再找投影局部极小值强制切开；
    4. 每块向外扩展收回白刀模边。
    """
    px = im.load()
    proj = [0] * w
    for x in range(w):
        c = 0
        for y in range(0, h, 2):
            r, g, b, a = px[x, y]
            if a > ALPHA_THRESHOLD and not _is_near_white(r, g, b):
                c += 1
        proj[x] = c

    # 确定性切分：n 个贴纸沿横向均匀排布，因此先取 n-1 个理论切点，
    # 再在每个理论切点附近 ±14% 格宽内找「彩色内容投影」的最小值，
    # 该处即真实留白。并列时取离理论切点最近的一列。
    cell = w / n
    cuts: List[int] = []
    for i in range(1, n):
        expect = cell * i
        half = cell * 0.14
        lo = max(1, int(expect - half))
        hi = min(w - 1, int(expect + half))
        best = min(range(lo, hi), key=lambda x: (proj[x], abs(x - expect)))
        cuts.append(best)

    bounds = [0] + cuts + [w]
    blocks: List[List[int]] = []
    for i in range(len(bounds) - 1):
        blocks.append([bounds[i], bounds[i + 1]])
    return blocks


def column_has_alpha(alpha, x: int, h: int, step: int,
                     y0: int = 0, y1: Optional[int] = None) -> bool:
    y1 = h if y1 is None else y1
    for y in range(max(0, y0), min(h, y1), step):
        if alpha[x, y] > ALPHA_THRESHOLD:
            return True
    return False


def row_has_alpha(alpha, y: int, w: int, step: int, x0: int, x1: int) -> bool:
    for x in range(max(0, x0), min(w, x1), step):
        if alpha[x, y] > ALPHA_THRESHOLD:
            return True
    return False


def expand_to_edge(alpha, comp: Sequence[int], w: int, h: int,
                   grow: int = 46,
                   limit: Optional[Tuple[int, int]] = None) -> Tuple[int, int, int, int]:
    """从彩色内容外接框向外扩展，把白刀模边收回格内。

    limit=(x0,x1) 时扩展不越过该区间，防止把相邻贴纸的边角一起带进来。
    """
    x0, y0, x1, y1 = comp
    lx0, lx1 = (0, w) if limit is None else limit
    step = 2
    gx0, gx1, gy0, gy1 = x0, x1, y0, y1
    while gx0 > lx0 and column_has_alpha(alpha, gx0 - 1, h, step, y0, y1):
        gx0 -= 1
        if x0 - gx0 > grow:
            break
    while gx1 < lx1 and column_has_alpha(alpha, gx1, h, step, y0, y1):
        gx1 += 1
        if gx1 - x1 > grow:
            break
    while gy0 > 0 and row_has_alpha(alpha, gy0 - 1, w, step, gx0, gx1):
        gy0 -= 1
        if y0 - gy0 > grow:
            break
    while gy1 < h and row_has_alpha(alpha, gy1, w, step, gx0, gx1):
        gy1 += 1
        if gy1 - y1 > grow:
            break
    return (gx0, gy0, gx1, gy1)


def components(alpha, w: int, h: int) -> List[Tuple[int, int, int, int, int]]:
    """按像素 4 连通划分前景块，返回 [(x0,y0,x1,y1,area)]（降采样 3 倍以提速）。"""
    step = 3
    gw, gh = (w + step - 1) // step, (h + step - 1) // step
    mask = bytearray(gw * gh)
    for gy in range(gh):
        for gx in range(gw):
            if alpha[min(gx * step, w - 1), min(gy * step, h - 1)] > ALPHA_THRESHOLD:
                mask[gy * gw + gx] = 1
    seen = bytearray(gw * gh)
    out: List[Tuple[int, int, int, int, int]] = []
    for gy in range(gh):
        for gx in range(gw):
            idx = gy * gw + gx
            if not mask[idx] or seen[idx]:
                continue
            stack = [(gx, gy)]
            seen[idx] = 1
            minx, maxx, miny, maxy, area = gx, gx, gy, gy, 0
            while stack:
                cx, cy = stack.pop()
                area += 1
                if cx < minx:
                    minx = cx
                if cx > maxx:
                    maxx = cx
                if cy < miny:
                    miny = cy
                if cy > maxy:
                    maxy = cy
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < gw and 0 <= ny < gh:
                        ni = ny * gw + nx
                        if mask[ni] and not seen[ni]:
                            seen[ni] = 1
                            stack.append((nx, ny))
            if area >= 40:  # 过滤零星噪点
                out.append((minx * step, miny * step,
                            min((maxx + 1) * step, w), min((maxy + 1) * step, h), area))
    return out


def group_components(comps: Sequence[Sequence[int]],
                     min_gap_ratio: float = 0.05) -> List[Dict[str, int]]:
    """把水平方向重叠或间距极小的连通块合并成同一张贴纸（例如角色与它的装饰星）。"""
    del min_gap_ratio  # 保留原签名，阈值未被使用
    comps = sorted(comps, key=lambda c: c[0])
    groups: List[Dict[str, int]] = []
    for c in comps:
        placed = False
        for g in groups:
            if c[0] <= g['x1'] + 12 and c[2] >= g['x0'] - 12:
                g['x0'] = min(g['x0'], c[0])
                g['y0'] = min(g['y0'], c[1])
                g['x1'] = max(g['x1'], c[2])
                g['y1'] = max(g['y1'], c[3])
                g['area'] += c[4]
                placed = True
                break
        if not placed:
            groups.append({'x0': c[0], 'y0': c[1], 'x1': c[2], 'y1': c[3], 'area': c[4]})
    # 合并后再跑一轮，处理合并产生的相邻
    changed = True
    while changed:
        changed = False
        out: List[Dict[str, int]] = []
        for g in groups:
            merged = False
            for o in out:
                if g['x0'] <= o['x1'] + 12 and g['x1'] >= o['x0'] - 12:
                    o['x0'] = min(o['x0'], g['x0'])
                    o['y0'] = min(o['y0'], g['y0'])
                    o['x1'] = max(o['x1'], g['x1'])
                    o['y1'] = max(o['y1'], g['y1'])
                    o['area'] += g['area']
                    merged = True
                    changed = True
                    break
            if not merged:
                out.append(dict(g))
        groups = out
    groups.sort(key=lambda g: g['x0'])
    return groups


def tight_box(alpha, x0: int, x1: int, w: int, h: int) -> Optional[Tuple[int, int, int, int]]:
    ys: List[int] = []
    for y in range(h):
        row = False
        for x in range(x0, x1, 2):
            if alpha[x, y] > ALPHA_THRESHOLD:
                row = True
                break
        if row:
            ys.append(y)
    if not ys:
        return None
    return (x0, ys[0], x1, ys[-1] + 1)


def discover_sheets(stickers_cfg: dict, root: pathlib.Path) -> List[str]:
    """Collect configured sheets plus any extra sheet files in assets/stickers/sheets."""
    ordered = list(stickers_cfg.keys())
    seen = set(ordered)
    sheets_dir = root / 'assets' / 'stickers' / 'sheets'
    if sheets_dir.exists():
        for p in sorted(sheets_dir.iterdir()):
            if p.is_file() and p.suffix.lower() in ('.png', '.webp') and p.stem not in seen:
                ordered.append(p.stem)
                seen.add(p.stem)
    return ordered


def guard_props_grid_conflict(argv: Sequence[str], root: pathlib.Path) -> None:
    """网格道具板与横排条带贴纸板互斥守卫。

    out/props-grid.json 存在说明本集用的是网格切分（结构化真源）。
    split_stickers.py 按列投影切横排板，会把网格板的切片整批清掉/覆盖，
    因此必须显式传 --allow-overwrite-props-grid 才放行。
    """
    if '--allow-overwrite-props-grid' in argv:
        return
    manifest = root / 'out' / 'props-grid.json'
    if manifest.is_file():
        raise SystemExit(
            f'检测到 {manifest}：本集已用网格道具板切分。\n'
            'split_stickers.py 按列投影切横排素材板，运行会覆盖 assets/stickers/split/ 下的网格切片。\n'
            '若确实要放弃网格切分改走横排条带，请显式传 --allow-overwrite-props-grid。'
        )


def run_split(
    root: pathlib.Path,
    argv: Sequence[str],
    *,
    load_episode_fn: Callable[[], dict],
    guard_props_grid: bool = True,
    dumps: JsonDumper = _default_json_dumps,
) -> int:
    """切分素材板并落盘 ``out/stickers.json``。

    执行顺序：**先 props-grid 守卫，再 load_episode**。

    Args:
        root: 剧集根目录。
        argv: 原始命令行参数（用于 ``--force`` 与 props-grid 守卫放行判定）。
        load_episode_fn: episode.json 加载器（无参，返回 dict）。
        guard_props_grid: 是否启用 props-grid 互斥守卫。
        dumps: JSON 序列化器。

    Returns:
        0 表示成功。
    """
    force = '--force' in argv
    if guard_props_grid:
        guard_props_grid_conflict(argv, root)

    episode = load_episode_fn()

    src_dirs = [
        root / 'assets' / 'stickers' / 'sheets',
        root / 'assets' / 'stickers',
    ]
    out_dir = root / 'assets' / 'stickers' / 'split'

    stickers_cfg = episode.get('stickers', {})
    sheets = discover_sheets(stickers_cfg, root)
    if not sheets:
        raise SystemExit('未找到任何素材板，请将 PNG/WebP 放入 assets/stickers/sheets/')
    counts = {k: len(v) for k, v in stickers_cfg.items()}
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest: Dict[str, Any] = {'pad': PAD, 'alphaThreshold': ALPHA_THRESHOLD, 'sheets': {}}
    total = 0
    if force:
        for f in out_dir.glob('*.png'):
            f.unlink()

    for name in sheets:
        src = load_sheet(name, src_dirs)
        if src is None:
            print(f'跳过（未找到）: {name}')
            continue
        im = Image.open(src).convert('RGBA')
        w, h = im.size
        alpha = im.getchannel('A').load()
        if name in counts and counts[name] > 0:
            n = counts[name]
            blocks = split_by_projection(im, w, h, n)
            if len(blocks) != n:
                print(f'  ! {name}: 切出 {len(blocks)} 块，配置 {n}，按实际块数处理')
        else:
            comps = content_components(im, w, h)
            groups = group_components([
                (c[0], c[1], c[2], c[3], (c[2] - c[0]) * (c[3] - c[1])) for c in comps
            ])
            blocks = [(g['x0'], g['x1']) for g in groups] if groups else [(0, w)]
            print(f'  * {name}: 自动识别 {len(blocks)} 格（未在 episode.json 中预设数量）')
        runs: List[Tuple[int, int, int, int]] = []
        for (x0, x1) in blocks:
            box = tight_box(alpha, x0, x1, w, h)
            if box is None:
                continue
            runs.append(expand_to_edge(alpha, box, w, h, limit=(x0, x1)))
        entries: List[Dict[str, Any]] = []
        for i, box in enumerate(runs, start=1):
            bx0, by0, bx1, by1 = box
            bx0 = max(0, bx0 - PAD)
            by0 = max(0, by0 - PAD)
            bx1 = min(w, bx1 + PAD)
            by1 = min(h, by1 + PAD)
            tile = im.crop((bx0, by0, bx1, by1))
            out = out_dir / f'{name}_{i}.png'
            if force or not out.exists():
                tile.save(out, 'PNG')
            a = tile.getchannel('A')
            entries.append({
                'file': str(out.relative_to(root)).replace('\\', '/'),
                'index': i,
                'cropBox': [bx0, by0, bx1, by1],
                'size': [tile.width, tile.height],
                'alphaMin': a.getextrema()[0],
                'alphaMax': a.getextrema()[1],
                'transparentCorners': [
                    a.getpixel((0, 0)), a.getpixel((tile.width - 1, 0)),
                    a.getpixel((0, tile.height - 1)), a.getpixel((tile.width - 1, tile.height - 1)),
                ],
            })
            total += 1
        manifest['sheets'][name] = {
            'source': str(src).replace('\\', '/'),
            'sourceSize': [w, h],
            'tiles': entries,
        }
        print(f'{name}: {len(entries)} 格  <- {src.name}')

    out_json = root / 'out' / 'stickers.json'
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(dumps(manifest), encoding='utf-8')
    print(f'共 {total} 格，清单写入 {out_json}')
    return 0


# ===========================================================================
# 2. ingest_sticker —— 白底生图 → 带白刀模边的透明 RGBA PNG + 双底色自检图
# ===========================================================================
def is_bg_candidate(px, x: int, y: int, white_min: int, sat_max: int) -> bool:
    r, g, b, _ = px[x, y]
    return min(r, g, b) >= white_min and (max(r, g, b) - min(r, g, b)) <= sat_max


def remove_white_bg_with_diecut(src: pathlib.Path, border_px: int = INGEST_DEFAULT_BORDER,
                                 white_min: int = INGEST_DEFAULT_WHITE_MIN,
                                 sat_max: int = INGEST_DEFAULT_SAT_MAX) -> Image.Image:
    """Exterior flood-fill to artwork ink outline, then dilate a clean white die-cut edge."""
    im = Image.open(src).convert('RGBA')
    w, h = im.size
    px = im.load()

    ext = bytearray(w * h)
    q: deque = deque()
    for x in range(w):
        for y in (0, h - 1):
            i = y * w + x
            if not ext[i] and is_bg_candidate(px, x, y, white_min, sat_max):
                ext[i] = 1
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            i = y * w + x
            if not ext[i] and is_bg_candidate(px, x, y, white_min, sat_max):
                ext[i] = 1
                q.append((x, y))

    while q:
        cx, cy = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < w and 0 <= ny < h:
                ni = ny * w + nx
                if not ext[ni] and is_bg_candidate(px, nx, ny, white_min, sat_max):
                    ext[ni] = 1
                    q.append((nx, ny))

    inner = Image.new('L', (w, h), 0)
    ipx = inner.load()
    for y in range(h):
        for x in range(w):
            if not ext[y * w + x]:
                ipx[x, y] = 255

    ksize = max(3, border_px * 2 + 1)
    border = inner.filter(ImageFilter.MaxFilter(ksize))
    aa_alpha = border.filter(ImageFilter.GaussianBlur(1.0))

    out = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    opx = out.load()
    apx = aa_alpha.load()
    for y in range(h):
        for x in range(w):
            a = apx[x, y]
            if a < 12:
                continue
            if ipx[x, y] > 0:
                r, g, b, _ = px[x, y]
                opx[x, y] = (r, g, b, 255)
            else:
                opx[x, y] = (255, 255, 255, min(255, int(a * 1.4)))
    return out


def make_dual_inspect(im: Image.Image, out_path: pathlib.Path) -> None:
    """Save a top-cream / bottom-dark-green inspection strip to verify edge cleanliness."""
    w, h = im.size
    canvas = Image.new('RGB', (w, h * 2), (247, 241, 227))
    dark = Image.new('RGB', (w, h), (31, 43, 34))
    canvas.paste(dark, (0, h))
    canvas.paste(im, (0, 0), im)
    canvas.paste(im, (0, h), im)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, 'PNG')


def run_ingest(
    *,
    input_path: pathlib.Path,
    out_path: pathlib.Path,
    border: int = INGEST_DEFAULT_BORDER,
    white_min: int = INGEST_DEFAULT_WHITE_MIN,
    inspect_path: Optional[pathlib.Path] = None,
    default_inspect_dir: pathlib.Path,
) -> int:
    """白底生图转透明 PNG + 双底色自检图。

    Args:
        input_path: 输入图片路径。
        out_path: 输出透明 PNG 路径。
        border: 白色刀模边半径（像素）。
        white_min: 外背景最低通道阈值。
        inspect_path: 显式自检图路径；None 时落到 ``default_inspect_dir``。
        default_inspect_dir: 默认自检图目录（由调用方指定）。

    Returns:
        0 表示成功。
    """
    src = pathlib.Path(input_path).resolve()
    dst = pathlib.Path(out_path).resolve()
    if not src.exists():
        raise SystemExit(f'找不到输入文件: {src}')

    res = remove_white_bg_with_diecut(src, border_px=border, white_min=white_min)
    dst.parent.mkdir(parents=True, exist_ok=True)
    res.save(dst, 'PNG')
    print(f'已输出透明贴纸板: {dst}  ({res.width}x{res.height})')

    target = (pathlib.Path(inspect_path) if inspect_path
              else (default_inspect_dir / f'{dst.stem}_inspect.png'))
    make_dual_inspect(res, target)
    print(f'双底色自检图: {target}')
    return 0


# ===========================================================================
# 3. clean_stickers —— 清理已切好的贴纸格子
# ===========================================================================
def label(mask, w: int, h: int):
    """四连通标记。返回 (labels, comps)，labels[i] 为像素 i 的连通域编号（-1 为背景），
    comps 为 [(域编号, 像素数)]。"""
    labels = [-1] * (w * h)
    comps: List[Tuple[int, int]] = []
    cur = 0
    for start in range(w * h):
        if not mask[start] or labels[start] != -1:
            continue
        stack = [start]
        labels[start] = cur
        area = 0
        while stack:
            i = stack.pop()
            area += 1
            x, y = i % w, i // w
            if x > 0 and mask[i - 1] and labels[i - 1] == -1:
                labels[i - 1] = cur
                stack.append(i - 1)
            if x < w - 1 and mask[i + 1] and labels[i + 1] == -1:
                labels[i + 1] = cur
                stack.append(i + 1)
            if y > 0 and mask[i - w] and labels[i - w] == -1:
                labels[i - w] = cur
                stack.append(i - w)
            if y < h - 1 and mask[i + w] and labels[i + w] == -1:
                labels[i + w] = cur
                stack.append(i + w)
        comps.append((cur, area))
        cur += 1
    return labels, comps


def erase_border_islands(im: Image.Image, main_points, c_labels, w: int, h: int,
                         edge: int = 2, max_area: int = 900) -> int:
    """抹掉「紧贴切边的孤悬挂块」——相邻贴纸漏进本格的头盔/刀模边残片。

    为什么需要额外这一步：相邻两张贴纸的白刀模边在切分后往往仍相连，
    残片的白色像素与主体的白边属于同一个 alpha 连通域，
    只按「alpha 连通域是否与主体重叠」判断会整块保留，残片就留在画面里。

    判定与擦除都收紧到最保守的一档，避免啃掉主体的刀模边：
      1. 彩色连通域不贴边（距四边都 > edge 像素）→ 内部装饰，保留；
      2. 面积过大 → 主体或主体部件，保留；
      3. 主体彩色像素任何一处落进该块外接框 → 与主体纠缠，放弃不动；
      4. 只在该块自身外接框内擦除，不外扩，不碰主体彩色所在的像素。
    """
    px = im.load()
    main_set = set(main_points)
    seen = bytearray(w * h)
    erased = 0
    for s in range(w * h):
        if not c_labels[s] or c_labels[s] == -1 or seen[s]:
            continue
        stack = [s]
        seen[s] = 1
        pts = []
        while stack:
            i = stack.pop()
            pts.append(i)
            x, y = i % w, i // w
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < w and 0 <= ny < h:
                    j = ny * w + nx
                    if c_labels[j] and c_labels[j] != -1 and not seen[j]:
                        seen[j] = 1
                        stack.append(j)
        if len(pts) > max_area:
            continue
        xs = [i % w for i in pts]
        ys = [i // w for i in pts]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        if min(x0, y0, w - 1 - x1, h - 1 - y1) > edge:
            continue                      # 不贴边 → 内部装饰
        entangled = any(
            main_set and (y * w + x) in main_set
            for y in range(max(0, y0), min(h, y1 + 1))
            for x in range(max(0, x0), min(w, x1 + 1))
        )
        if entangled:
            continue                      # 与主体彩色相交 → 不动，宁留残片
        for y in range(max(0, y0), min(h, y1 + 1)):
            for x in range(max(0, x0), min(w, x1 + 1)):
                if px[x, y][3] > 0:
                    px[x, y] = (0, 0, 0, 0)
                    erased += 1
    return erased


def clean(path: pathlib.Path, *, erase_islands: bool = False):
    """清理单张已切好的贴纸 PNG。

    做法（每张已切好的 PNG）：
      1. 求「彩色内容」连通域（近白像素不算），取面积最大的作为主体；
      2. 在 alpha 通道上求连通域，找出与主体有重叠的那些，保留；
      3. 其余 alpha 一律置 0，并重新收紧外接框。

    Args:
        path: 已切好的贴纸 PNG 路径。
        erase_islands: True 时追加「贴切边孤悬小块」擦除。

    Returns:
        ``(清理后的 Image, 被清除的像素数)``。
    """
    im = Image.open(path).convert('RGBA')
    w, h = im.size
    px = im.load()

    colored = [False] * (w * h)
    alpha_mask = [False] * (w * h)
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            i = y * w + x
            if a > ALPHA_THRESHOLD:
                alpha_mask[i] = True
                if not _is_near_white(r, g, b):
                    colored[i] = True

    if not any(colored):
        return im, 0

    c_labels, c_comps = label(colored, w, h)
    if not c_comps:
        return im, 0
    main_lab = max(c_comps, key=lambda c: c[1])[0]

    a_labels, _a_comps = label(alpha_mask, w, h)
    keep = set()
    for i in range(w * h):
        if c_labels[i] == main_lab:
            keep.add(a_labels[i])

    removed = 0
    for y in range(h):
        for x in range(w):
            i = y * w + x
            if alpha_mask[i] and a_labels[i] not in keep:
                px[x, y] = (0, 0, 0, 0)
                removed += 1

    if erase_islands:
        # 第二步：擦掉「贴切边的小块彩色残片 + 其外侧白边」，补 alpha 连通域判据的漏洞
        main_points = [i for i in range(w * h) if c_labels[i] == main_lab]
        removed += erase_border_islands(im, main_points, c_labels, w, h)

    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    return im, removed


def run_clean(
    root: pathlib.Path,
    *,
    erase_islands: bool = False,
    dumps: JsonDumper = _default_json_dumps,
) -> int:
    """清理 ``assets/stickers/split/*.png`` 并同步更新 ``out/stickers.json``。

    Args:
        root: 剧集根目录。
        erase_islands: 是否启用贴边孤悬小块擦除。
        dumps: JSON 序列化器。

    Returns:
        0 表示成功。
    """
    split_dir = root / 'assets' / 'stickers' / 'split'
    files = sorted(split_dir.glob('*.png'))
    if not files:
        raise SystemExit('没有可清理的贴纸，请先运行 scripts/tools/split_stickers.py')

    manifest_path = root / 'out' / 'stickers.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    by_file: Dict[str, Tuple[str, dict]] = {}
    for sheet, v in manifest['sheets'].items():
        for t in v['tiles']:
            by_file[pathlib.Path(t['file']).name] = (sheet, t)

    total_removed = 0
    for f in files:
        im, removed = clean(f, erase_islands=erase_islands)
        total_removed += removed
        im.save(f, 'PNG')
        key = f.name
        if key in by_file:
            _sheet, t = by_file[key]
            a = im.getchannel('A')
            t['size'] = [im.width, im.height]
            t['cleaned'] = True
            t['removedPixels'] = removed
            t['alphaMin'] = a.getextrema()[0]
            t['alphaMax'] = a.getextrema()[1]
            t['transparentCorners'] = [
                a.getpixel((0, 0)), a.getpixel((im.width - 1, 0)),
                a.getpixel((0, im.height - 1)), a.getpixel((im.width - 1, im.height - 1)),
            ]
        print(f'{f.name}: 清除 {removed} 像素 -> {im.width}x{im.height}')

    manifest_path.write_text(dumps(manifest), encoding='utf-8')
    print(f'共清除 {total_removed} 像素，清单已更新: {manifest_path}')
    return 0


# ===========================================================================
# 4. gen_sticker_index —— out/stickers.json → project/js/sticker-size.js
# ===========================================================================
def run_gen_index(
    root: pathlib.Path,
    argv: Sequence[str],
    *,
    load_episode_fn: Callable[[], dict],
    guard_props_grid: bool = True,
) -> int:
    """从 ``out/stickers.json`` 生成前端用的贴纸尺寸表。

    尺寸直接取自实际切分结果，渲染时按真实宽高比摆放，避免拉伸变形。

    执行顺序：**先 props-grid 守卫，再 load_episode**。

    Args:
        root: 剧集根目录。
        argv: 原始命令行参数（仅用于 props-grid 守卫放行判定）。
        load_episode_fn: episode.json 加载器（无参，返回 dict）。
        guard_props_grid: 是否启用 props-grid 互斥守卫。

    Returns:
        0 表示成功。
    """
    if guard_props_grid:
        guard_props_grid_conflict(argv, root)

    names_map = load_episode_fn().get('stickers', {})
    m = json.loads((root / 'out' / 'stickers.json').read_text(encoding='utf-8'))
    out = ['/* 贴纸实际像素尺寸与命名：由 tools/gen_sticker_index.py 生成，请勿手改。 */',
           "'use strict';", '', 'const STICKER_SIZE = {']
    for sheet, v in m['sheets'].items():
        names = names_map.get(sheet)
        if not names:
            names = [f'tile_{i}' for i in range(1, len(v['tiles']) + 1)]
        elif len(names) != len(v['tiles']):
            raise SystemExit(
                f"{sheet}: 命名 {len(names)} 个，实际切出 {len(v['tiles'])} 格，不一致")
        out.append(f'  {sheet}: {{')
        for t, nm in zip(v['tiles'], names):
            w, h = t['size']
            out.append(f"    {nm}: {{ w: {w}, h: {h}, file: '{t['file']}' }},")
        out.append('  },')
    out.append('};')
    path = root / 'project' / 'js' / 'sticker-size.js'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(out) + '\n', encoding='utf-8')
    total = sum(len(v['tiles']) for v in m['sheets'].values())
    print(f'写入 {path}，共 {total} 张')
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    """本模块无独立 CLI；CLI 由仓库内薄桥接脚本提供（需注入各自的根目录解析器）。"""
    print(__doc__.strip())
    return 0


if __name__ == '__main__':
    sys.exit(main())
