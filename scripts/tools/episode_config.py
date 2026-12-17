#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared loader, SSOT episode-root resolver, and compact JSON helper across tools."""
from __future__ import annotations

import json
import os
import pathlib
import re
from dataclasses import dataclass


def resolve_episode_root(
    explicit: str | pathlib.Path | None = None,
    *,
    fallback_file: str | pathlib.Path | None = None,
) -> pathlib.Path:
    """Resolve active episode root with single-source-of-truth priority:

    1. Explicit path argument (`explicit`);
    2. Environment variable `EPISODE_DIR` (used by `scripts/run_tool.py`);
    3. Logical parent of the invoking tool (`Path(fallback_file).absolute().parent.parent`)
       if it contains `episode.json` (preserves Windows Junction path without resolving away);
    4. `Path.cwd()` or its ancestors containing `episode.json`;
    5. Fallback to `Path(fallback_file or __file__).resolve().parent.parent`.
    """
    if explicit:
        return pathlib.Path(explicit).expanduser().resolve()

    env_dir = os.environ.get("EPISODE_DIR", "").strip()
    if env_dir:
        return pathlib.Path(env_dir).expanduser().resolve()

    ref_file = pathlib.Path(fallback_file) if fallback_file else pathlib.Path(__file__)
    logical_root = ref_file.absolute().parent.parent
    if (logical_root / "episode.json").is_file():
        return logical_root

    cwd = pathlib.Path.cwd()
    for cand in (cwd, *cwd.parents):
        if (cand / "episode.json").is_file():
            return cand

    return ref_file.resolve().parent.parent


ROOT = resolve_episode_root()

_COMPACT_ARRAY_RE = re.compile(
    r"\[\n(?:\s+(?:-?\d+(?:\.\d+)?|true|false|null|\"[^\"\n]{0,40}\"),?\n)+\s+\]"
)


def dumps_compact_json(obj: object) -> str:
    """Serialize JSON with indent=2 while folding short primitive arrays onto one line."""
    raw = json.dumps(obj, ensure_ascii=False, indent=2)

    def _collapse(match: re.Match[str]) -> str:
        items = [ln.strip().rstrip(",") for ln in match.group(0).splitlines()[1:-1]]
        joined = "[" + ", ".join(items) + "]"
        return joined if len(joined) <= 96 else match.group(0)

    return _COMPACT_ARRAY_RE.sub(_collapse, raw) + "\n"


def load_episode(root: pathlib.Path | None = None) -> dict:
    """Load and validate episode.json for the active episode root."""
    ep_root = root or resolve_episode_root()
    cfg_path = ep_root / "episode.json"
    if not cfg_path.exists():
        raise SystemExit(f"缺少配置文件: {cfg_path}")
    return json.loads(cfg_path.read_text(encoding="utf-8"))


def resolve_path(rel_or_abs: str, root: pathlib.Path | None = None) -> pathlib.Path:
    """Resolve a project-relative path against the active episode root."""
    p = pathlib.Path(rel_or_abs)
    return p if p.is_absolute() else ((root or resolve_episode_root()) / p)


# --------------------------------------------------------------------------- #
# Typed episode.json schema & validator
# --------------------------------------------------------------------------- #

ALLOWED_TEMPLATES = ("sticker",)
ALLOWED_DIMENSIONS = ((1920, 1080), (1080, 1920))
REQUIRED_FPS = 30
FORBIDDEN_AUDIO_SOURCES = ("edge-tts", "azure-tts", "gptsovits", "system-tts")
KNOWN_AUDIO_SOURCES = ("existing-audio", "manual", "external-tts", "voice-clone-tts", "skipped")
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
STICKER_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_-]*$")

_SHEET_SUFFIXES = (".png", ".webp")


@dataclass(frozen=True)
class EpisodeConfig:
    """Typed view over ``episode.json`` (only the fields the pipeline contracts on)."""

    template: str
    title: str
    top_label: str
    output_name: str
    width: int
    height: int
    fps: int
    audio: str
    bgm: str
    script: str
    audio_source: str
    subtitle_max_chars_per_line: int
    scene_groups: tuple[tuple[int, int], ...]
    stickers: dict[str, tuple[str, ...]]
    theme: dict[str, str]

    @classmethod
    def from_dict(cls, cfg: dict) -> "EpisodeConfig":
        """Build a typed config from a raw ``episode.json`` dict (missing keys use defaults)."""
        raw_groups = cfg.get("sceneGroups") or []
        scene_groups = tuple((int(g[0]), int(g[1])) for g in raw_groups if _is_int_pair(g))
        raw_stickers = cfg.get("stickers") or {}
        stickers = {
            str(key): tuple(str(v) for v in (value or []))
            for key, value in raw_stickers.items()
        }
        theme = {
            str(k): str(v)
            for k, v in (cfg.get("theme") or {}).items()
            if isinstance(v, str)
        }
        return cls(
            template=str(cfg.get("template", "")),
            title=str(cfg.get("title", "")),
            top_label=str(cfg.get("topLabel", "")),
            output_name=str(cfg.get("outputName", "")),
            width=_as_int(cfg.get("width"), 0),
            height=_as_int(cfg.get("height"), 0),
            fps=_as_int(cfg.get("fps"), 0),
            audio=str(cfg.get("audio", "")),
            bgm=str(cfg.get("bgm", "")),
            script=str(cfg.get("script", "")),
            audio_source=str(cfg.get("audioSource", "")),
            subtitle_max_chars_per_line=_as_int(cfg.get("subtitleMaxCharsPerLine"), 0),
            scene_groups=scene_groups,
            stickers=stickers,
            theme=theme,
        )


def _as_int(value: object, default: int) -> int:
    """Coerce to int without raising; bools are rejected because they are not real dimensions."""
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return int(value)


def _is_int_pair(value: object) -> bool:
    """True when ``value`` is a 2-element list/tuple of real ints (bools excluded)."""
    return (
        isinstance(value, (list, tuple))
        and len(value) == 2
        and all(isinstance(v, int) and not isinstance(v, bool) for v in value)
    )


def collect_sheet_stems(ep_root: pathlib.Path) -> list[str]:
    """Return sorted stems of every sticker sheet image under ``<ep_root>/assets/stickers/sheets``."""
    sheets_dir = ep_root / "assets" / "stickers" / "sheets"
    if not sheets_dir.is_dir():
        return []
    return sorted(
        p.stem
        for p in sheets_dir.iterdir()
        if p.is_file() and p.suffix.lower() in _SHEET_SUFFIXES
    )


def validate_episode_config(
    cfg: dict, ep_root: pathlib.Path | None = None
) -> list[str]:
    """Validate a raw ``episode.json`` dict.

    Returns a list of human-readable error strings; an empty list means valid.
    """
    errors: list[str] = []
    if not isinstance(cfg, dict):
        return ["episode.json 顶层必须是 JSON 对象"]

    template = cfg.get("template")
    if template not in ALLOWED_TEMPLATES:
        errors.append(
            f"template 必须是 {ALLOWED_TEMPLATES} 之一，当前为 {template!r}"
        )

    for key in ("title", "topLabel"):
        value = cfg.get(key)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{key} 必须是非空字符串，当前为 {value!r}")

    width = cfg.get("width")
    height = cfg.get("height")
    if (width, height) not in ALLOWED_DIMENSIONS:
        errors.append(
            f"(width, height) 必须在 {ALLOWED_DIMENSIONS} 中，当前为 ({width!r}, {height!r})"
        )
    fps = cfg.get("fps")
    if fps != REQUIRED_FPS or isinstance(fps, bool):
        errors.append(f"fps 必须是 {REQUIRED_FPS}，当前为 {fps!r}")

    theme = cfg.get("theme")
    if theme is not None:
        if not isinstance(theme, dict):
            errors.append(f"theme 必须是对象，当前为 {type(theme).__name__}")
        else:
            for key, value in theme.items():
                if not isinstance(value, str) or not HEX_COLOR_RE.match(value):
                    errors.append(f"theme.{key} 必须是 #RRGGBB 十六进制颜色，当前为 {value!r}")

    audio_source = cfg.get("audioSource")
    if isinstance(audio_source, str) and audio_source.strip():
        lowered = audio_source.lower()
        for forbidden in FORBIDDEN_AUDIO_SOURCES:
            if forbidden in lowered:
                errors.append(
                    f"audioSource 严禁包含 {forbidden!r}（配音来源约束），当前为 {audio_source!r}"
                )

    max_chars = cfg.get("subtitleMaxCharsPerLine")
    if max_chars is not None:
        is_landscape = isinstance(width, int) and isinstance(height, int) and width >= height
        low, high = (20, 34) if is_landscape else (12, 24)
        if isinstance(max_chars, bool) or not isinstance(max_chars, int):
            errors.append(
                f"subtitleMaxCharsPerLine 必须是整数，当前为 {max_chars!r}"
            )
        elif not low <= max_chars <= high:
            errors.append(
                f"subtitleMaxCharsPerLine 在{'横屏' if is_landscape else '竖屏'}下必须在 "
                f"[{low}, {high}] 内，当前为 {max_chars}"
            )

    scene_groups = cfg.get("sceneGroups")
    if scene_groups:
        if not isinstance(scene_groups, list):
            errors.append("sceneGroups 必须是 [[start, end], ...] 数组")
        else:
            prev_end: int | None = None
            for idx, group in enumerate(scene_groups):
                label = f"sceneGroups[{idx}]"
                if not _is_int_pair(group):
                    errors.append(f"{label} 必须是两个整数 [start, end]，当前为 {group!r}")
                    continue
                start, end = group
                if start < 1:
                    errors.append(f"{label} 的 start 必须 >= 1，当前为 {start}")
                if start > end:
                    errors.append(f"{label} 的 start 必须 <= end，当前为 [{start}, {end}]")
                if prev_end is None:
                    if start != 1:
                        errors.append(f"{label} 首个分组必须从句子 1 开始，当前为 {start}")
                elif start != prev_end + 1:
                    errors.append(
                        f"{label} 必须紧接上一组末尾（上一组 end={prev_end}，期望 start={prev_end + 1}），"
                        f"当前为 {start}"
                    )
                prev_end = end

    if ep_root is not None:
        stems = collect_sheet_stems(pathlib.Path(ep_root))
        if stems:
            stickers = cfg.get("stickers")
            if not isinstance(stickers, dict):
                errors.append("stickers 必须是 {sheetStem: [stickerName, ...]} 对象")
            else:
                for stem in stems:
                    names = stickers.get(stem)
                    if not isinstance(names, list) or not names:
                        errors.append(
                            f"贴纸板 {stem!r} 存在于 assets/stickers/sheets/ 但未在 stickers 中声明非空名称列表"
                        )
                        continue
                    for name in names:
                        if not isinstance(name, str) or not STICKER_NAME_RE.match(name):
                            errors.append(
                                f"stickers[{stem!r}] 含非法贴纸名 {name!r}"
                                f"（须匹配 {STICKER_NAME_RE.pattern}）"
                            )

    return errors
