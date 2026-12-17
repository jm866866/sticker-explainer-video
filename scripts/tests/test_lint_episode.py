#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for the typed episode schema, the EP001-EP010 contract linter, and the CI gate."""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
TOOLS_DIR = REPO_ROOT / "scripts" / "tools"
SCRIPTS_DIR = REPO_ROOT / "scripts"
TEMPLATE_DIR = SCRIPTS_DIR / "templates" / "sticker"
RUN_TOOL = SCRIPTS_DIR / "run_tool.py"
LINT_TOOL = TOOLS_DIR / "lint_episode.py"
CI_CHECK = SCRIPTS_DIR / "ci_check.py"
MINIMAL_DEMO_DIR = REPO_ROOT / "examples" / "minimal-demo"

for p in (TOOLS_DIR, SCRIPTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import ci_check  # noqa: E402
from episode_config import EpisodeConfig, validate_episode_config  # noqa: E402
from lint_episode import lint_episode  # noqa: E402

BASE_CFG = {
    "template": "sticker",
    "title": "测试剧集",
    "topLabel": "知识小实验",
    "outputName": "episode.mp4",
    "width": 1920,
    "height": 1080,
    "fps": 30,
    "theme": {"cream": "#f7f1e3", "green": "#29432f"},
    "audio": "assets/audio/narration.mp3",
    "bgm": "assets/audio/bgm/bgm_main.wav",
    "script": "assets/narration.txt",
    "audioSource": "external-tts",
    "subtitleMaxCharsPerLine": 26,
    "sceneGroups": [[1, 2], [3, 4]],
    "stickers": {"props": ["vault", "ledger"]},
}


# --------------------------------------------------------------------------- #
# 夹具
# --------------------------------------------------------------------------- #


def make_episode(tmp_path: pathlib.Path, name: str = "ep") -> pathlib.Path:
    """复制 sticker 模板为可破坏的临时剧集（templates/sticker 本身保持只读）。"""
    ep = tmp_path / name
    shutil.copytree(TEMPLATE_DIR, ep)
    return ep


def rule_ids(result: dict) -> set[str]:
    return {issue["rule_id"] for issue in result["errors"]}


def write_cfg(ep: pathlib.Path, **overrides) -> None:
    cfg = dict(BASE_CFG)
    cfg.update(overrides)
    (ep / "episode.json").write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# --------------------------------------------------------------------------- #
# EpisodeConfig & validate_episode_config
# --------------------------------------------------------------------------- #


def test_episode_config_from_dict_normal_path():
    cfg = EpisodeConfig.from_dict(BASE_CFG)
    assert cfg.template == "sticker"
    assert cfg.top_label == "知识小实验"
    assert (cfg.width, cfg.height, cfg.fps) == (1920, 1080, 30)
    assert cfg.audio_source == "external-tts"
    assert cfg.subtitle_max_chars_per_line == 26
    assert cfg.scene_groups == ((1, 2), (3, 4))
    assert cfg.stickers == {"props": ("vault", "ledger")}
    assert cfg.theme["cream"] == "#f7f1e3"


def test_episode_config_defaults_when_keys_missing():
    cfg = EpisodeConfig.from_dict({"template": "sticker"})
    assert cfg.title == ""
    assert cfg.scene_groups == ()
    assert cfg.stickers == {}
    assert cfg.theme == {}
    assert cfg.subtitle_max_chars_per_line == 0


def test_validate_normal_path_is_clean():
    assert validate_episode_config(BASE_CFG) == []


@pytest.mark.parametrize("value", [20, 26, 34])
def test_validate_landscape_subtitle_boundaries(value):
    assert validate_episode_config({**BASE_CFG, "subtitleMaxCharsPerLine": value}) == []


@pytest.mark.parametrize("value", [19, 35])
def test_validate_landscape_subtitle_out_of_range(value):
    errors = validate_episode_config({**BASE_CFG, "subtitleMaxCharsPerLine": value})
    assert any("subtitleMaxCharsPerLine" in e for e in errors)


@pytest.mark.parametrize("value", [12, 18, 24])
def test_validate_portrait_subtitle_boundaries(value):
    cfg = {**BASE_CFG, "width": 1080, "height": 1920, "subtitleMaxCharsPerLine": value}
    assert validate_episode_config(cfg) == []


@pytest.mark.parametrize("value", [11, 25])
def test_validate_portrait_subtitle_out_of_range(value):
    cfg = {**BASE_CFG, "width": 1080, "height": 1920, "subtitleMaxCharsPerLine": value}
    errors = validate_episode_config(cfg)
    assert any("subtitleMaxCharsPerLine" in e for e in errors)


def test_validate_subtitle_non_int_rejected():
    errors = validate_episode_config({**BASE_CFG, "subtitleMaxCharsPerLine": "26"})
    assert any("必须是整数" in e for e in errors)


def test_validate_scene_groups_contiguous_ok():
    cfg = {**BASE_CFG, "sceneGroups": [[1, 1], [2, 3], [4, 4], [5, 9]]}
    assert validate_episode_config(cfg) == []


@pytest.mark.parametrize(
    "groups",
    [
        [[2, 3], [4, 5]],  # 未从 1 开始
        [[1, 2], [4, 5]],  # 中间有缺口
        [[1, 3], [3, 5]],  # 重叠
        [[1, 2], [2, 3]],  # 重叠
        [[1, 5], [2, 3]],  # start > end
        [[0, 2]],  # start < 1
        [[1, "2"]],  # 非整数
    ],
)
def test_validate_scene_groups_non_contiguous_rejected(groups):
    errors = validate_episode_config({**BASE_CFG, "sceneGroups": groups})
    assert any("sceneGroups" in e for e in errors)


def test_validate_rejects_bad_template():
    errors = validate_episode_config({**BASE_CFG, "template": "paper-news"})
    assert any("template" in e for e in errors)


def test_validate_rejects_bad_dimensions():
    errors = validate_episode_config({**BASE_CFG, "width": 1280, "height": 720})
    assert any("(width, height)" in e for e in errors)


def test_validate_rejects_bad_fps():
    errors = validate_episode_config({**BASE_CFG, "fps": 60})
    assert any("fps" in e for e in errors)


def test_validate_rejects_empty_title_and_top_label():
    errors = validate_episode_config({**BASE_CFG, "title": "  ", "topLabel": ""})
    assert any("title" in e for e in errors)
    assert any("topLabel" in e for e in errors)


def test_validate_rejects_forbidden_audio_source():
    for bad in ("edge-tts", "EDGE-TTS", "azure-tts", "gptsovits", "system-tts"):
        errors = validate_episode_config({**BASE_CFG, "audioSource": bad})
        assert any("audioSource" in e for e in errors), bad


def test_validate_allows_clean_audio_source_and_empty():
    for ok in ("existing-audio", "manual", "external-tts", "voice-clone-tts", "skipped"):
        assert validate_episode_config({**BASE_CFG, "audioSource": ok}) == [], ok
    assert validate_episode_config({**BASE_CFG, "audioSource": ""}) == []


def test_validate_rejects_bad_hex_color():
    errors = validate_episode_config(
        {**BASE_CFG, "theme": {"cream": "#f7f1e", "green": "29432f", "tomato": "#GGGGGG"}}
    )
    assert len(errors) == 3
    assert all("十六进制颜色" in e for e in errors)


def test_validate_rejects_non_dict_theme():
    errors = validate_episode_config({**BASE_CFG, "theme": "#f7f1e3"})
    assert any("theme 必须是对象" in e for e in errors)


def test_validate_undeclared_sticker_sheet_on_disk(tmp_path):
    sheets = tmp_path / "assets" / "stickers" / "sheets"
    sheets.mkdir(parents=True)
    (sheets / "char_demo.png").write_bytes(b"x")
    (sheets / "props.webp").write_bytes(b"x")

    cfg = {**BASE_CFG, "stickers": {"props": ["vault"]}}
    errors = validate_episode_config(cfg, tmp_path)
    assert any("char_demo" in e for e in errors)
    assert not any("props" in e for e in errors)

    ok = {**BASE_CFG, "stickers": {"props": ["vault"], "char_demo": ["happy", "angry"]}}
    assert validate_episode_config(ok, tmp_path) == []


def test_validate_rejects_illegal_sticker_name(tmp_path):
    sheets = tmp_path / "assets" / "stickers" / "sheets"
    sheets.mkdir(parents=True)
    (sheets / "props.png").write_bytes(b"x")
    cfg = {**BASE_CFG, "stickers": {"props": ["1bad name"]}}
    errors = validate_episode_config(cfg, tmp_path)
    assert any("非法贴纸名" in e for e in errors)


def test_validate_skips_disk_check_without_ep_root(tmp_path):
    sheets = tmp_path / "assets" / "stickers" / "sheets"
    sheets.mkdir(parents=True)
    (sheets / "char_demo.png").write_bytes(b"x")
    assert validate_episode_config({**BASE_CFG, "stickers": {}}) == []


def test_minimal_demo_episode_config_is_valid():
    cfg = json.loads((MINIMAL_DEMO_DIR / "episode.json").read_text(encoding="utf-8"))
    assert cfg["template"] == "sticker"
    assert cfg["title"] == "复利是怎么悄悄滚大的"
    assert validate_episode_config(cfg, MINIMAL_DEMO_DIR) == []


# --------------------------------------------------------------------------- #
# EP001-EP010：正向基线 + 定向反例
# --------------------------------------------------------------------------- #


def test_template_passes_lint():
    result = lint_episode(TEMPLATE_DIR)
    assert result["passed"] is True, result["errors"]
    assert result["errors"] == []


def test_all_rules_are_reported_in_checks():
    result = lint_episode(TEMPLATE_DIR)
    assert [c["rule_id"] for c in result["checks"]] == [
        f"EP{i:03d}" for i in range(1, 11)
    ]
    assert all(c["checked"] for c in result["checks"])


def test_ep001_bad_template_fails(tmp_path):
    ep = make_episode(tmp_path)
    write_cfg(ep, template="paper-news")
    result = lint_episode(ep)
    assert "EP001" in rule_ids(result)
    assert result["passed"] is False


def test_ep001_forbidden_audio_source_fails(tmp_path):
    ep = make_episode(tmp_path)
    write_cfg(ep, audioSource="edge-tts")
    assert "EP001" in rule_ids(lint_episode(ep))


def test_ep001_missing_episode_json_fails(tmp_path):
    ep = make_episode(tmp_path)
    (ep / "episode.json").unlink()
    assert "EP001" in rule_ids(lint_episode(ep))


def test_ep002_missing_skeleton_file_fails(tmp_path):
    ep = make_episode(tmp_path)
    (ep / "project" / "compositions" / "chrome.html").unlink()
    result = lint_episode(ep)
    assert "EP002" in rule_ids(result)


def test_ep002_legacy_render_js_fails(tmp_path):
    ep = make_episode(tmp_path)
    (ep / "project" / "js" / "render.js").write_text("// legacy", encoding="utf-8")
    assert "EP002" in rule_ids(lint_episode(ep))


def test_ep002_node_modules_fails(tmp_path):
    ep = make_episode(tmp_path)
    (ep / "project" / "node_modules").mkdir()
    assert "EP002" in rule_ids(lint_episode(ep))


def test_ep003_gsap_from_call_fails(tmp_path):
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8")
    text = text.replace(
        'tl.fromTo("#s1-badge"',
        'tl.from("#s1-badge", { opacity: 0 }, 0);\n      tl.fromTo("#s1-badge"',
        1,
    )
    scene.write_text(text, encoding="utf-8")
    result = lint_episode(ep)
    assert "EP003" in rule_ids(result)


def test_ep003_array_from_is_not_flagged(tmp_path):
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8")
    text = text.replace(
        "window.__timelines = window.__timelines || {};",
        "const list = Array.from(document.querySelectorAll('.x'));\n"
        "      window.__timelines = window.__timelines || {};",
        1,
    )
    scene.write_text(text, encoding="utf-8")
    assert "EP003" not in rule_ids(lint_episode(ep))


def test_ep003_unpaused_timeline_fails(tmp_path):
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    scene.write_text(
        scene.read_text(encoding="utf-8").replace(
            "gsap.timeline({ paused: true })", "gsap.timeline()", 1
        ),
        encoding="utf-8",
    )
    assert "EP003" in rule_ids(lint_episode(ep))


def test_ep003_missing_timeline_registration_fails(tmp_path):
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    scene.write_text(
        scene.read_text(encoding="utf-8").replace(
            'window.__timelines["scene-01"] = tl;', "// 未注册时间轴", 1
        ),
        encoding="utf-8",
    )
    assert "EP003" in rule_ids(lint_episode(ep))


def test_ep004_tween_on_clip_selector_fails(tmp_path):
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8").replace(
        'window.__timelines["scene-01"] = tl;',
        'tl.to(".clip", { opacity: 1, duration: 0.2 }, 0);\n'
        '      window.__timelines["scene-01"] = tl;',
        1,
    )
    scene.write_text(text, encoding="utf-8")
    assert "EP004" in rule_ids(lint_episode(ep))


def test_ep004_tween_on_clip_id_fails(tmp_path):
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8").replace(
        'window.__timelines["scene-01"] = tl;',
        'tl.fromTo("#s1-stage", { opacity: 0 }, { opacity: 1, duration: 0.2 }, 0);\n'
        '      window.__timelines["scene-01"] = tl;',
        1,
    )
    scene.write_text(text, encoding="utf-8")
    assert "EP004" in rule_ids(lint_episode(ep))


def test_ep004_tween_on_clip_class_without_id_fails(tmp_path):
    """<div class="clip"> 没有 id 时，.clip 类选择器仍须被 EP004 拦下。"""
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8").replace(
        '<div id="s1-stage" class="clip scene-stage"', '<div class="clip scene-stage"', 1
    )
    text = text.replace(
        'window.__timelines["scene-01"] = tl;',
        'tl.to(".clip", { x: 10, duration: 0.2 }, 0);\n'
        '      window.__timelines["scene-01"] = tl;',
        1,
    )
    scene.write_text(text, encoding="utf-8")
    assert 'id="s1-stage"' not in text
    result = lint_episode(ep)
    assert "EP004" in rule_ids(result)
    assert any(
        e["rule_id"] == "EP004" and ".clip" in e["message"] for e in result["errors"]
    ), result["errors"]


def test_ep005_external_font_url_fails(tmp_path):
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8").replace(
        "url('assets/fonts/NotoSansSC-Bold.otf')",
        "url('https://fonts.googleapis.com/css2?family=Noto')",
        1,
    )
    scene.write_text(text, encoding="utf-8")
    assert "EP005" in rule_ids(lint_episode(ep))


def test_ep005_unauthorized_font_file_fails(tmp_path):
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8").replace(
        "url('assets/fonts/NotoSansSC-Bold.otf')",
        "url('assets/fonts/AlibabaPuHuiTi-Bold.otf')",
        1,
    )
    scene.write_text(text, encoding="utf-8")
    assert "EP005" in rule_ids(lint_episode(ep))


def test_ep005_undeclared_font_family_fails(tmp_path):
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8").replace(
        "font-family: 'HFNotoSansSC', sans-serif;",
        "font-family: 'PingFang SC', sans-serif;",
        1,
    )
    scene.write_text(text, encoding="utf-8")
    assert "EP005" in rule_ids(lint_episode(ep))


def test_ep006_missing_disclaimer_fails(tmp_path):
    ep = make_episode(tmp_path)
    chrome = ep / "project" / "compositions" / "chrome.html"
    chrome.write_text(
        chrome.read_text(encoding="utf-8").replace(
            "内容仅作科普，不构成任何投资建议", "投资有风险", 1
        ),
        encoding="utf-8",
    )
    assert "EP006" in rule_ids(lint_episode(ep))


def test_ep006_missing_safe_zone_fails(tmp_path):
    ep = make_episode(tmp_path)
    chrome = ep / "project" / "compositions" / "chrome.html"
    chrome.write_text(
        chrome.read_text(encoding="utf-8").replace("top: 110px;", "top: 90px;", 1),
        encoding="utf-8",
    )
    assert "EP006" in rule_ids(lint_episode(ep))


def test_ep006_landscape_caption_margin_fails(tmp_path):
    ep = make_episode(tmp_path)
    captions = ep / "project" / "compositions" / "captions.html"
    captions.write_text(
        captions.read_text(encoding="utf-8").replace("bottom: 84px;", "bottom: 40px;", 1),
        encoding="utf-8",
    )
    assert "EP006" in rule_ids(lint_episode(ep))


def test_ep006_portrait_caption_margin_fails(tmp_path):
    ep = make_episode(tmp_path)
    write_cfg(ep, width=1080, height=1920, subtitleMaxCharsPerLine=20)
    captions = ep / "project" / "compositions" / "captions.html"
    captions.write_text(
        captions.read_text(encoding="utf-8").replace("bottom: 84px;", "bottom: 120px;", 1),
        encoding="utf-8",
    )
    assert "EP006" in rule_ids(lint_episode(ep))


def test_ep007_missing_model_js_fails(tmp_path):
    ep = make_episode(tmp_path)
    (ep / "project" / "js" / "model.js").unlink()
    assert "EP007" in rule_ids(lint_episode(ep))


def test_ep007_lerp_in_scene_fails(tmp_path):
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    scene.write_text(
        scene.read_text(encoding="utf-8").replace(
            'window.__timelines["scene-01"] = tl;',
            'tl.to("#s1-badge", { x: lerp(0, 100, 0.5), duration: 0.2 }, 0);\n'
            '      window.__timelines["scene-01"] = tl;',
            1,
        ),
        encoding="utf-8",
    )
    assert "EP007" in rule_ids(lint_episode(ep))


def test_ep007_lerp_with_allow_marker_passes(tmp_path):
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    scene.write_text(
        scene.read_text(encoding="utf-8").replace(
            'window.__timelines["scene-01"] = tl;',
            'tl.to("#s1-badge", { x: lerp(0, 100, 0.5), duration: 0.2 }, 0); // allow-lerp\n'
            '      window.__timelines["scene-01"] = tl;',
            1,
        ),
        encoding="utf-8",
    )
    assert "EP007" not in rule_ids(lint_episode(ep))


def test_ep007_lerp_definition_in_lib_js_not_flagged(tmp_path):
    ep = make_episode(tmp_path)
    lib = ep / "project" / "js" / "lib.js"
    lib.write_text(
        lib.read_text(encoding="utf-8") + "\nconst lerp = (a, b, t) => a + (b - a) * t;\n",
        encoding="utf-8",
    )
    assert "EP007" not in rule_ids(lint_episode(ep))


def test_ep007_model_js_syntax_error_fails(tmp_path):
    if shutil.which("node") is None:
        pytest.skip("node 不在 PATH 上")
    ep = make_episode(tmp_path)
    (ep / "project" / "js" / "model.js").write_text("const MODEL = {", encoding="utf-8")
    assert "EP007" in rule_ids(lint_episode(ep))


def test_ep008_scene_gap_fails(tmp_path):
    ep = make_episode(tmp_path)
    index = ep / "project" / "index.html"
    index.write_text(
        index.read_text(encoding="utf-8").replace(
            'data-composition-src="compositions/scene-01.html"\n        data-start="0"\n        data-duration="9"',
            'data-composition-src="compositions/scene-01.html"\n        data-start="0"\n        data-duration="4"',
            1,
        ),
        encoding="utf-8",
    )
    assert "EP008" in rule_ids(lint_episode(ep))


def test_ep008_missing_composition_src_fails(tmp_path):
    ep = make_episode(tmp_path)
    (ep / "project" / "compositions" / "scene-01.html").unlink()
    result = lint_episode(ep)
    assert "EP008" in rule_ids(result)
    assert "EP002" in rule_ids(result)


def test_ep008_scene_groups_count_mismatch_fails(tmp_path):
    ep = make_episode(tmp_path)
    write_cfg(ep, sceneGroups=[[1, 2], [3, 4], [5, 6]])
    assert "EP008" in rule_ids(lint_episode(ep))


TWO_CHAR_IMGS = (
    '<img id="s1-char-a" src="assets/stickers/split/char_alpha_1.png" alt="a" />\n'
    '<img id="s1-char-b" src="assets/stickers/split/char_beta_1.png" alt="b" />\n'
    '<div id="s1-arrow" class="s1-arrow-wrap" data-layout-ignore>'
)

# 匹配整行「终态 opacity: 0」的退场补间：
#   .to(sel, { ... opacity: 0 ... })            —— toVars 就是首个对象
#   .fromTo(sel, {from}, { ... opacity: 0 ...}) —— 只认第二个对象（toVars）
_FADE_OUT_LINE_RE = re.compile(
    r"\.(?:to|set)\s*\([^)]*\{[^{}]*\bopacity\s*:\s*0(?![\d.])"
    r"|\.fromTo\s*\([^,]+,\s*\{[^{}]*\}\s*,\s*\{[^{}]*\bopacity\s*:\s*0(?![\d.])"
)


def scene_with_two_characters(ep: pathlib.Path, *, with_handoff: bool) -> None:
    """把 template scene-01 改写成「同场两角色」场景，可选是否带 opacity 退场交接。

    with_handoff=False 时**保留模板全部正常入场 fromTo**（fromVars 里的 opacity: 0
    不是退场），只去掉/不添加任何终态 opacity: 0 的退场补间。
    """
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8").replace(
        '<div id="s1-arrow" class="s1-arrow-wrap" data-layout-ignore>',
        TWO_CHAR_IMGS,
        1,
    )
    if with_handoff:
        text = text.replace(
            'window.__timelines["scene-01"] = tl;',
            'tl.to("#s1-char-a", { opacity: 0, duration: 0.2 }, 3);\n'
            '      window.__timelines["scene-01"] = tl;',
            1,
        )
    else:
        # 模板自带补间全部是入场（toVars 为 opacity: 1），原样保留即可；
        # 仅当模板里真出现终态 opacity: 0 的退场补间时才需剔除。
        text = "\n".join(
            ln
            for ln in text.splitlines()
            if not _FADE_OUT_LINE_RE.search(ln)
        )
    scene.write_text(text, encoding="utf-8")


def test_ep009_multiple_characters_without_handoff_fails(tmp_path):
    ep = make_episode(tmp_path)
    scene_with_two_characters(ep, with_handoff=False)
    scene = ep / "project" / "compositions" / "scene-01.html"
    # 关键回归：正常入场 fromTo(fromVars opacity:0 → toVars opacity:1) 必须原样保留，
    # 否则这条用例就会把「把入场误判成退场」的 bug 一起掩盖掉。
    assert 'tl.fromTo("#s1-badge", { opacity: 0, y: -18' in scene.read_text(encoding="utf-8")
    result = lint_episode(ep)
    assert "EP009" in rule_ids(result)
    assert any(
        e["rule_id"] == "EP009" and "缺少 opacity 退场交接" in e["message"]
        for e in result["errors"]
    ), result["errors"]


def test_ep009_entrance_fromto_with_fromvars_opacity_zero_still_needs_handoff(tmp_path):
    """入场 fromTo 的 fromVars 含 opacity: 0 不等于退场交接，EP009 必须照报。"""
    ep = make_episode(tmp_path)
    scene_with_two_characters(ep, with_handoff=False)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8").replace(
        'window.__timelines["scene-01"] = tl;',
        'tl.fromTo("#s1-char-a", { opacity: 0, x: -20 }, { opacity: 1, x: 0, duration: 0.2 }, 0);\n'
        '      window.__timelines["scene-01"] = tl;',
        1,
    )
    scene.write_text(text, encoding="utf-8")
    assert "EP009" in rule_ids(lint_episode(ep))


def test_ep009_fromto_with_tovars_opacity_zero_passes(tmp_path):
    """fromTo 的 toVars 显式 opacity: 0 属于真退场交接，EP009 应放行。"""
    ep = make_episode(tmp_path)
    scene_with_two_characters(ep, with_handoff=False)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8").replace(
        'window.__timelines["scene-01"] = tl;',
        'tl.fromTo("#s1-char-a", { opacity: 1 }, { opacity: 0, duration: 0.2 }, 3);\n'
        '      window.__timelines["scene-01"] = tl;',
        1,
    )
    scene.write_text(text, encoding="utf-8")
    assert "EP009" not in rule_ids(lint_episode(ep))


def test_ep009_multiple_characters_with_handoff_passes(tmp_path):
    ep = make_episode(tmp_path)
    scene_with_two_characters(ep, with_handoff=True)
    assert "EP009" not in rule_ids(lint_episode(ep))


def test_ep009_unrelated_badge_fadeout_does_not_satisfy_handoff(tmp_path):
    """只让与角色无关的 #s1-badge 退场不算角色交接，EP009 必须照报。"""
    ep = make_episode(tmp_path)
    scene_with_two_characters(ep, with_handoff=False)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8").replace(
        'window.__timelines["scene-01"] = tl;',
        'tl.to("#s1-badge", { opacity: 0, duration: 0.2 }, 3);\n'
        '      window.__timelines["scene-01"] = tl;',
        1,
    )
    scene.write_text(text, encoding="utf-8")
    result = lint_episode(ep)
    assert "EP009" in rule_ids(result)
    assert any(
        e["rule_id"] == "EP009" and "缺少 opacity 退场交接" in e["message"]
        for e in result["errors"]
    ), result["errors"]


def test_ep010_undeclared_referenced_split_sticker_fails(tmp_path):
    """分镜引用了某块贴纸板的切分图，但 episode.json stickers 未声明该板。"""
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    scene.write_text(
        scene.read_text(encoding="utf-8").replace(
            '<div id="s1-badge" class="s1-badge">',
            '<img src="assets/stickers/split/char_demo_1.png" alt="x" />\n'
            '<div id="s1-badge" class="s1-badge">',
            1,
        ),
        encoding="utf-8",
    )
    write_cfg(ep, stickers={"props": ["vault"]})
    # 落盘文件存在，只缺声明
    target = ep / "project" / "assets" / "stickers" / "split"
    target.mkdir(parents=True, exist_ok=True)
    (target / "char_demo_1.png").write_bytes(b"x")
    result = lint_episode(ep)
    assert "EP010" in rule_ids(result)
    assert any(
        e["rule_id"] == "EP010" and "char_demo" in e["message"] for e in result["errors"]
    ), result["errors"]


def test_ep010_missing_referenced_split_sticker_file_fails(tmp_path):
    """分镜引用了已声明的贴纸板，但切分图文件并未落盘。"""
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    scene.write_text(
        scene.read_text(encoding="utf-8").replace(
            '<div id="s1-badge" class="s1-badge">',
            '<img src="assets/stickers/split/props_9.png" alt="x" />\n'
            '<div id="s1-badge" class="s1-badge">',
            1,
        ),
        encoding="utf-8",
    )
    write_cfg(ep, stickers={"props": ["vault"]})
    result = lint_episode(ep)
    assert "EP010" in rule_ids(result)
    assert any(
        e["rule_id"] == "EP010" and "props_9.png" in e["message"]
        for e in result["errors"]
    ), result["errors"]


def test_ep010_template_placeholder_in_customized_episode_fails(tmp_path):
    """标题已定制，但分镜仍残留原始模板占位符 —— 必须报 EP010。"""
    ep = make_episode(tmp_path)
    write_cfg(ep, title="复利机制拆解")
    result = lint_episode(ep)
    assert "EP010" in rule_ids(result)
    assert any(
        e["rule_id"] == "EP010" and "占位符" in e["message"] for e in result["errors"]
    ), result["errors"]


def test_ep010_template_itself_passes_with_placeholder_title(tmp_path):
    """模板自身标题就是占位符，不应被 EP010 误报。"""
    result = lint_episode(TEMPLATE_DIR)
    assert "EP010" not in rule_ids(result)
    assert result["passed"] is True, result["errors"]


def test_ep009_parent_directory_traversal_fails(tmp_path):
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8").replace(
        '<div id="s1-badge" class="s1-badge">',
        '<img src="../shared/assets/stickers/split/char_demo_1.png" alt="x" />\n'
        '<div id="s1-badge" class="s1-badge">',
        1,
    )
    scene.write_text(text, encoding="utf-8")
    assert "EP009" in rule_ids(lint_episode(ep))


def test_ep009_parent_directory_traversal_with_backslashes_fails(tmp_path):
    """Windows 反斜杠形式的上传目录穿越同样必须被 EP009 拦下。"""
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8").replace(
        '<div id="s1-badge" class="s1-badge">',
        '<img src="..\\shared\\assets\\stickers\\split\\char_demo_1.png" alt="x" />\n'
        '<div id="s1-badge" class="s1-badge">',
        1,
    )
    scene.write_text(text, encoding="utf-8")
    result = lint_episode(ep)
    assert "EP009" in rule_ids(result)
    assert any(
        e["rule_id"] == "EP009" and "上级目录" in e["message"]
        for e in result["errors"]
    ), result["errors"]


@pytest.mark.parametrize(
    "bad_ref",
    [
        "C:\\demo\\stickers\\char_demo_1.png",
        "/home/example/stickers/char_demo_1.png",
        "/Users/example/stickers/char_demo_1.png",
        "file:///tmp/stickers/char_demo_1.png",
    ],
)
def test_ep009_absolute_os_path_fails(tmp_path, bad_ref):
    ep = make_episode(tmp_path)
    scene = ep / "project" / "compositions" / "scene-01.html"
    text = scene.read_text(encoding="utf-8").replace(
        '<div id="s1-badge" class="s1-badge">',
        f'<img src="{bad_ref}" alt="x" />\n'
        '<div id="s1-badge" class="s1-badge">',
        1,
    )
    scene.write_text(text, encoding="utf-8")
    assert "EP009" in rule_ids(lint_episode(ep))


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def test_run_tool_lint_episode_cli_passing():
    proc = subprocess.run(
        [sys.executable, str(RUN_TOOL), str(TEMPLATE_DIR), "lint_episode", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["passed"] is True
    assert payload["errors"] == []


def test_run_tool_lint_episode_cli_failing(tmp_path):
    ep = make_episode(tmp_path)
    write_cfg(ep, template="paper-news")
    proc = subprocess.run(
        [sys.executable, str(RUN_TOOL), str(ep), "lint_episode", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["passed"] is False
    assert "EP001" in {e["rule_id"] for e in payload["errors"]}


def test_lint_episode_script_cli_on_template():
    proc = subprocess.run(
        [sys.executable, str(LINT_TOOL), "--episode-dir", str(TEMPLATE_DIR), "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["passed"] is True


# --------------------------------------------------------------------------- #
# ci_check
# --------------------------------------------------------------------------- #


def test_parse_gallery_extracts_rows(tmp_path):
    out_dir = tmp_path / "output"
    out_dir.mkdir()
    (out_dir / "GALLERY.md").write_text(
        "# 剧集画廊\n\n"
        "| 日期 | 剧集 (`output/<slug>`) | 模板 | 架构代际 | 状态 | 备注 |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- |\n"
        "| 2026-01-01 | `2026-01-01-compound-interest` | `sticker` | `HyperFrames 多场景` | **已验收模板** | 示例 |\n"
        "| 2026-01-02 | `2026-01-02-draft` | `sticker` | `HyperFrames 多场景` | 待确认 | 草稿 |\n",
        encoding="utf-8",
    )
    rows = ci_check.parse_gallery(tmp_path)
    assert len(rows) == 2
    by_slug = {r["slug"]: r for r in rows}
    assert by_slug["2026-01-01-compound-interest"]["status"] == "已验收模板"
    assert by_slug["2026-01-01-compound-interest"]["architecture"] == "HyperFrames 多场景"
    assert by_slug["2026-01-01-compound-interest"]["template"] == "sticker"
    assert by_slug["2026-01-02-draft"]["status"] == "待确认"


def test_parse_gallery_missing_file_returns_empty(tmp_path):
    assert ci_check.parse_gallery(tmp_path) == []


def test_ignore_files_are_identical():
    rulesets = [
        ci_check._normalized_ignore_rules(REPO_ROOT / name) for name in ci_check.IGNORE_FILES
    ]
    assert all(rulesets), "忽略文件不得为空"
    assert rulesets[0] == rulesets[1] == rulesets[2]


def test_repo_hygiene_gate_passes():
    gate = ci_check.gate_repo_hygiene()
    assert gate["passed"] is True, gate["failures"]


def test_lint_episodes_gate_passes():
    gate = ci_check.gate_lint_episodes()
    assert gate["passed"] is True, gate["failures"]


def test_lint_episodes_gate_includes_accepted_gallery_rows(tmp_path, monkeypatch):
    """存在 output/GALLERY.md 时，已验收剧集也必须通过体检。"""
    fake_root = tmp_path / "repo"
    (fake_root / "output" / "2026-01-01-broken").mkdir(parents=True)
    (fake_root / "scripts" / "templates" / "sticker").mkdir(parents=True)
    shutil.copytree(TEMPLATE_DIR, fake_root / "scripts" / "templates" / "sticker", dirs_exist_ok=True)
    (fake_root / "output" / "GALLERY.md").write_text(
        "| 日期 | 剧集 (`output/<slug>`) | 模板 | 架构代际 | 状态 | 备注 |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- |\n"
        "| 2026-01-01 | `2026-01-01-broken` | `sticker` | `HyperFrames 多场景` | **已验收模板** | 缺文件 |\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(ci_check, "REPO_ROOT", fake_root)
    monkeypatch.setattr(ci_check, "TEMPLATE_DIR", fake_root / "scripts" / "templates" / "sticker")
    gate = ci_check.gate_lint_episodes()
    assert gate["passed"] is False
    assert any("2026-01-01-broken" in f for f in gate["failures"])


def test_ci_check_end_to_end_passes():
    proc = subprocess.run(
        [sys.executable, str(CI_CHECK), "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["passed"] is True
    assert [g["gate"] for g in payload["gates"]] == [
        "py_compile",
        "pytest",
        "lint_episodes",
        "repo_hygiene",
    ]
    assert all(g["passed"] for g in payload["gates"])
    # 嵌套运行时必须跳过 pytest 闸，否则 ci_check → pytest → ci_check 无限递归
    assert payload["gates"][1]["skipped"] is True


@pytest.mark.skipif(
    os.environ.get("CI_CHECK_NESTED") == "1",
    reason="已处于 ci_check 派生的嵌套 pytest 中，再跑本用例会无限递归",
)
def test_ci_check_pytest_gate_runs_for_real_outside_pytest():
    env = {k: v for k, v in os.environ.items() if k not in ("CI_CHECK_NESTED", "PYTEST_CURRENT_TEST")}
    proc = subprocess.run(
        [sys.executable, str(CI_CHECK), "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["gates"][1]["skipped"] is False
    assert payload["gates"][1]["passed"] is True
