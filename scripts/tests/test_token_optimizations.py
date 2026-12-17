#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for SSOT tool runner, root resolution, compact JSON, and optional Contact Sheet."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

import pytest
from PIL import Image

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
TOOLS_DIR = REPO_ROOT / "scripts" / "tools"
SCRIPTS_DIR = REPO_ROOT / "scripts"
RUN_TOOL = SCRIPTS_DIR / "run_tool.py"


def _skill_scripts(env_var: str, skill_name: str) -> pathlib.Path:
    base = os.environ.get(env_var, "").strip()
    root = pathlib.Path(base).expanduser() if base else pathlib.Path.home() / ".agents" / "skills" / skill_name
    return root / "scripts"


HF_RV_SCRIPTS = _skill_scripts("HYPERFRAMES_RENDER_VERIFY_DIR", "hyperframes-render-verify")
HAS_CONTACT_SHEET = (HF_RV_SCRIPTS / "contact_sheet.py").is_file()

for p in (TOOLS_DIR, SCRIPTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from episode_config import dumps_compact_json, resolve_episode_root  # noqa: E402
import run_tool  # noqa: E402


def test_resolve_episode_root_priority(tmp_path, monkeypatch):
    ep_env = tmp_path / "ep_env"
    ep_cwd = tmp_path / "ep_cwd"
    ep_explicit = tmp_path / "ep_explicit"
    for d in (ep_env, ep_cwd, ep_explicit):
        d.mkdir()
        (d / "episode.json").write_text("{}", encoding="utf-8")

    monkeypatch.chdir(ep_cwd)
    monkeypatch.delenv("EPISODE_DIR", raising=False)
    # 无 EPISODE_DIR 且 fallback 不含 episode.json -> 命中 CWD
    assert resolve_episode_root(fallback_file=tmp_path / "other" / "tool.py") == ep_cwd

    # EPISODE_DIR 优先于 CWD
    monkeypatch.setenv("EPISODE_DIR", str(ep_env))
    assert resolve_episode_root(fallback_file=tmp_path / "other" / "tool.py") == ep_env.resolve()

    # 显式参数最高优先级
    assert resolve_episode_root(ep_explicit, fallback_file=tmp_path / "other" / "tool.py") == ep_explicit.resolve()


def test_dumps_compact_json_roundtrip_and_shrink():
    sample = {
        "pad": 8,
        "sheets": {
            "char_demo": {
                "sourceSize": [1774, 887],
                "tiles": [
                    {
                        "file": "assets/stickers/split/char_demo_1.png",
                        "cropBox": [0, 241, 451, 611],
                        "size": [451, 370],
                        "transparentCorners": [0, 0, 0, 0],
                    }
                ],
            }
        },
    }
    pretty = json.dumps(sample, ensure_ascii=False, indent=2)
    compact = dumps_compact_json(sample)
    assert json.loads(compact) == sample
    assert compact.count("\n") < pretty.count("\n") * 0.65


@pytest.mark.skipif(not HAS_CONTACT_SHEET, reason="可选外部技能 hyperframes-render-verify 未安装")
def test_contact_sheet_normal_and_empty_boundary(tmp_path):
    if str(HF_RV_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(HF_RV_SCRIPTS))
    from contact_sheet import build_contact_sheet  # noqa: E402

    assert build_contact_sheet([], tmp_path / "empty.jpg") is None

    items = []
    for idx, color in enumerate([(220, 60, 60), (60, 180, 90), (60, 120, 220), (230, 190, 50)], start=1):
        p = tmp_path / f"frame_{idx}.png"
        Image.new("RGB", (1080, 1920), color).save(p, "PNG")
        items.append((f"t=0{idx}.00s", p))

    out_jpg = tmp_path / "sheet.jpg"
    meta = build_contact_sheet(items, out_jpg)
    assert meta is not None
    assert out_jpg.is_file()
    assert meta["count"] == 4
    assert meta["grid"] == [4, 1]
    assert meta["size"][0] >= 1680
    assert meta["bytes"] > 0


def test_run_tool_executes_ssot_without_episode_tools_copy(tmp_path):
    # 模拟一个完全没有 tools/ 目录的剧集，验证可直接通过 run_tool.py 调真身
    ep = tmp_path / "ep_zero_copy"
    (ep / "project" / "js").mkdir(parents=True)
    (ep / "out").mkdir(parents=True)
    (ep / "episode.json").write_text(
        json.dumps({"template": "sticker", "title": "测试科普", "stickers": {"props": ["coin"]}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (ep / "out" / "stickers.json").write_text(
        json.dumps(
            {
                "sheets": {
                    "props": {
                        "tiles": [
                            {"file": "assets/stickers/split/props_1.png", "size": [128, 128]}
                        ]
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    proc = subprocess.run(
        [sys.executable, str(RUN_TOOL), str(ep), "gen_sticker_index"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    sticker_js = ep / "project" / "js" / "sticker-size.js"
    assert sticker_js.is_file()
    assert "coin: { w: 128, h: 128, file: 'assets/stickers/split/props_1.png' }" in sticker_js.read_text(encoding="utf-8")


def test_run_tool_failure_paths():
    bad_ep = subprocess.run(
        [sys.executable, str(RUN_TOOL), "__missing_episode_xyz__", "verify"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert bad_ep.returncode != 0
    assert "找不到剧集目录" in (bad_ep.stderr + bad_ep.stdout)

    bad_tool = subprocess.run(
        [sys.executable, str(RUN_TOOL), str(REPO_ROOT / "scripts" / "templates" / "sticker"), "__no_such_tool__"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert bad_tool.returncode != 0
    assert "未找到真身工具" in (bad_tool.stderr + bad_tool.stdout)


def test_run_tool_lists_local_tools_without_external_skills():
    tools = set(run_tool.list_tools())
    expected_local = {
        "build_timeline",
        "clean_stickers",
        "gen_sticker_index",
        "lint_episode",
        "make_cover",
        "split_stickers",
    }
    assert expected_local <= tools
    assert "episode_config" not in tools
    resolved = run_tool.resolve_tool_path("lint_episode")
    assert resolved is not None and resolved.is_file()
    assert resolved.parent == TOOLS_DIR


def test_open_source_root_docs_and_ignore_files():
    for rel in (".aiignore", ".cursorignore", ".claudeignore"):
        assert (REPO_ROOT / rel).is_file(), f"Missing {rel}"
    for required in (
        "README.md",
        "LICENSE",
        "CONTRIBUTING.md",
        "SKILL.md",
        "AGENTS.md",
        "CLAUDE.md",
        "assets/README.md",
        ".env.example",
        "scripts/doctor.py",
        "scripts/requirements.txt",
        "examples/minimal-demo/README.md",
        "examples/minimal-demo/episode.json",
        "examples/minimal-demo/cover_props.json",
        "examples/minimal-demo/assets/narration.txt",
        "examples/minimal-demo/raw/2026-01-01-compound-interest/文案.txt",
        "examples/minimal-demo/raw/2026-01-01-compound-interest/ground_truth.json",
    ):
        assert (REPO_ROOT / required).is_file(), f"Missing {required}"
    # 死文档必须已被删除
    for dead in (
        "docs/pitfalls.md",
        "docs/publishing-spec.md",
        "scripts/templates/sticker/README.md",
        "raw/README.md",
    ):
        assert not (REPO_ROOT / dead).exists(), f"死文档未删除: {dead}"
    ag_path = REPO_ROOT / "AGENTS.md"
    ag = ag_path.read_text(encoding="utf-8")
    # 常驻 AGENTS.md 体积门禁：不超过 2200 字节（防文档膨胀），且必须指向核心可执行真身入口
    assert len(ag.encode("utf-8")) <= 2200
    # CLAUDE.md 必须存在且与 AGENTS.md 逐字节一致
    claude_path = REPO_ROOT / "CLAUDE.md"
    assert claude_path.is_file(), "CLAUDE.md 必须存在"
    assert claude_path.read_bytes() == ag_path.read_bytes(), "CLAUDE.md 必须与 AGENTS.md 字节完全一致"
    for must in ("scripts/ci_check.py", "scripts/doctor.py", "scripts/run_tool.py", "scripts/pipeline/init_episode.py"):
        assert must in ag


def _external_skill_paths() -> dict[str, pathlib.Path]:
    social = _skill_scripts("SOCIAL_PUBLISH_PACK_SKILL_DIR", "social-publish-pack")
    compliance = _skill_scripts("BIQIAOBAO_SCRIPT_WRITER_DIR", "biqiaobao-script-writer") / "compliance"
    return {
        "hf_render": HF_RV_SCRIPTS / "hf_render.py",
        "verify": HF_RV_SCRIPTS / "verify_delivery.py",
        "verify_delivery": HF_RV_SCRIPTS / "verify_delivery.py",
        "contact_sheet": HF_RV_SCRIPTS / "contact_sheet.py",
        "make_social_package": social / "social_package.py",
        "social_package": social / "social_package.py",
        "lint_rules_loader": compliance / "lint_rules_loader.py",
        "compliance_rules": compliance / "compliance_rules.py",
    }


HAS_ALL_EXTERNAL_SKILLS = all(p.is_file() for p in _external_skill_paths().values())


@pytest.mark.skipif(not HAS_ALL_EXTERNAL_SKILLS, reason="可选外部技能（渲染验收/发布文案/合规词库）未全部安装")
def test_run_tool_routes_optional_external_tools_when_installed():
    for name in _external_skill_paths():
        resolved = run_tool.resolve_tool_path(name)
        assert resolved is not None and resolved.is_file(), f"{name} 未解析到有效文件"
        assert resolved.parent != TOOLS_DIR, f"{name} 应路由至外部技能而非本地脚本: {resolved}"
