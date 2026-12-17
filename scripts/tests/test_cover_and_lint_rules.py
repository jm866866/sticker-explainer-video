#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for cover default guard, allow_web3 override, and optional external skill integration.

Core cover tests run fully standalone via the bundled `_cover_contract_fallback`.
Tests that require optional external skills are skipped automatically when unavailable.
"""
import json
import os
import sys
from pathlib import Path

import pytest

TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"


def _crop_pixels(im, box):
    c = im.crop(box)
    return list(c.get_flattened_data()) if hasattr(c, "get_flattened_data") else list(c.getdata())


def _skill_scripts(env_var: str, skill_name: str) -> Path:
    base = os.environ.get(env_var, "").strip()
    root = Path(base).expanduser() if base else Path.home() / ".agents" / "skills" / skill_name
    return root / "scripts"


SOCIAL_SCRIPTS = _skill_scripts("SOCIAL_PUBLISH_PACK_SKILL_DIR", "social-publish-pack")
COMPLIANCE_SCRIPTS = _skill_scripts("BIQIAOBAO_SCRIPT_WRITER_DIR", "biqiaobao-script-writer") / "compliance"
COMPLIANCE_CONFIGS = COMPLIANCE_SCRIPTS.parent.parent / "configs"
HAS_SOCIAL = (SOCIAL_SCRIPTS / "social_package.py").is_file()
HAS_COMPLIANCE = (COMPLIANCE_SCRIPTS / "lint_rules_loader.py").is_file()

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import make_cover as mc  # noqa: E402


@pytest.mark.parametrize("size", [(1080, 1920), (1920, 1080), (1080, 1440)])
def test_sticker_cover_rejects_web3_by_default(tmp_path, size):
    out = tmp_path / f"c_{size[0]}x{size[1]}.png"
    with pytest.raises(ValueError, match="--allow-web3"):
        mc._render_sticker_cover(
            output_path=out,
            size=size,
            props={"tagText": "Web3真相", "hookLine1": "测试标题", "hookLine2": "第二行", "takeawayText": ""},
            theme={},
            char_path=None,
            prop_path=None,
        )
    assert not out.exists()


@pytest.mark.parametrize(
    "bad_text",
    [
        "Web3真相",
        "web3科普",
        "WEB3",
        "什么是 Web 3",
        "$100瞬间归零",
        "＄500瞬间归零",
        "₿崩盘真相",
        "BTC暴跌",
        "什么是DeFi",
        "出U被冻卡",
        "永续合约爆仓",
        "庄家砸盘",
        "资金池崩了",
        "炒币陷阱",
        "一夜暴富",
        "稳赚不赔",
        "链上真相",
        "链上防骗小实验",
        "区块链揭秘",
    ],
)
def test_sticker_cover_rejects_web3_words(tmp_path, bad_text):
    out = tmp_path / "c.png"
    with pytest.raises(ValueError, match="--allow-web3"):
        mc._render_sticker_cover(
            output_path=out,
            size=(1080, 1920),
            props={"tagText": bad_text, "hookLine1": "测试标题", "hookLine2": "第二行", "takeawayText": ""},
            theme={},
            char_path=None,
            prop_path=None,
        )
    assert not out.exists()


@pytest.mark.parametrize("bad_ellipsis", ["只是复制粘贴…", "为什么会..."])
def test_sticker_cover_rejects_ellipsis_truncation(tmp_path, bad_ellipsis):
    out = tmp_path / "ellipsis.png"
    with pytest.raises(ValueError, match="省略号"):
        mc._render_sticker_cover(
            output_path=out,
            size=(1080, 1440),
            props={"tagText": "知识小实验", "hookLine1": bad_ellipsis, "hookLine2": "看懂机制", "takeawayText": ""},
            theme={},
            char_path=None,
            prop_path=None,
            allow_web3=True,
        )
    assert not out.exists()


@pytest.mark.parametrize("safe_text", ["智能合约机制", "买USB线避坑", "method拆解", "商业真相"])
def test_sticker_cover_no_false_positives(safe_text):
    mc.assert_cover_text_compliant(safe_text)


def test_cover_styles_locked_to_sticker_only_and_dual_sizes():
    assert mc.COVER_STYLES == ("sticker",)
    assert mc.COVER_SIZES == {"9_16": (1080, 1920), "16_9": (1920, 1080)}
    with pytest.raises(ValueError, match="--allow-web3"):
        mc.assert_cover_text_compliant("知识小实验", "Web3观察", allow_web3=False)


def test_dual_safezone_renders_bleed_clean_and_cli_qa_and_crops(tmp_path, monkeypatch):
    """验证双安全区母版：上下/左右 240px 纯奶油网格出血无越界，支持 --qa-safezone 与 --emit-crops。"""
    from PIL import Image

    repo_root = Path(__file__).resolve().parent.parent.parent
    sample_char = repo_root / "assets" / "stickers" / "split" / "char_demo_2.png"
    sample_prop = repo_root / "assets" / "stickers" / "split" / "props_1.png"

    ep = tmp_path / "ep"
    out_dir = ep / "out"
    (ep / "assets").mkdir(parents=True)
    (ep / "assets" / "narration.txt").write_text("一分钱没押，凭啥成董事长。\n看清规则漏洞。\n", encoding="utf-8")
    (ep / "episode.json").write_text(
        json.dumps({"template": "sticker", "title": "治理突袭", "topLabel": "知识小实验"}, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(mc, "ROOT", ep)
    monkeypatch.setattr(mc, "OUT", out_dir)
    monkeypatch.setattr(mc, "FRAMES", ep / "work" / "frames")

    cli_args = [
        "--tag", "知识小实验 · 治理漏洞",
        "--line1", "一分钱没押",
        "--line2", "凭啥当老板？",
        "--takeaway", "投票前先看清锁定期限",
        "--skip-gif",
        "--skip-package",
        "--qa-safezone",
        "--emit-crops",
    ]
    if sample_char.is_file():
        cli_args.extend(["--char", str(sample_char)])
    if sample_prop.is_file():
        cli_args.extend(["--prop", str(sample_prop)])

    assert mc.main(cli_args) == 0

    for fname, expected_size in (
        ("cover_9_16.png", (1080, 1920)),
        ("cover_16_9.png", (1920, 1080)),
        ("qa_vertical_safezone.png", (1080, 1920)),
        ("qa_horizontal_safezone.png", (1920, 1080)),
        ("cover_3_4.png", (1080, 1440)),
        ("cover_4_3.png", (1440, 1080)),
    ):
        p = out_dir / fname
        assert p.is_file(), f"缺少输出文件: {p}"
        with Image.open(p) as im:
            assert im.size == expected_size

    # 校验 9:16 上下 240px 仅含奶油纸底与淡网格（亮度高、无深绿/番茄红像素入侵）
    with Image.open(out_dir / "cover_9_16.png") as im_v:
        rgb_v = im_v.convert("RGB")
        for box in ((0, 0, 1080, 238), (0, 1682, 1080, 1920)):
            px = _crop_pixels(rgb_v, box)
            assert all(r >= 200 and g >= 200 and b >= 180 for r, g, b in px), f"9:16 出血区 {box} 出现非奶油网格越界元素"

    # 校验 16:9 左右 240px（y >= 20 排除顶部双饰条）仅含奶油纸底与淡网格
    with Image.open(out_dir / "cover_16_9.png") as im_h:
        rgb_h = im_h.convert("RGB")
        for box in ((0, 20, 238, 1080), (1682, 20, 1920, 1080)):
            px = _crop_pixels(rgb_h, box)
            assert all(r >= 200 and g >= 200 and b >= 180 for r, g, b in px), f"16:9 出血区 {box} 出现非奶油网格越界元素"


def test_cover_allows_web3_when_explicitly_enabled(tmp_path):
    out = tmp_path / "overseas.png"
    mc._render_sticker_cover(
        output_path=out,
        size=(1080, 1440),
        props={"tagText": "Web3 知识实验", "hookLine1": "同样盯住一美元", "hookLine2": "凭啥有的却归零？", "takeawayText": "先查储备审计"},
        theme={},
        char_path=None,
        prop_path=None,
        allow_web3=True,
    )
    assert out.is_file() and out.stat().st_size > 0


@pytest.mark.skipif(
    not (HAS_SOCIAL and HAS_COMPLIANCE),
    reason="可选外部技能 social-publish-pack / biqiaobao-script-writer 未安装",
)
def test_script_rules_not_blocking_web3_and_social_pkg_clean(tmp_path):
    for p in (SOCIAL_SCRIPTS, COMPLIANCE_SCRIPTS):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    import social_package as msp  # noqa: E402
    from lint_rules_loader import RuleEngine, load_rules  # noqa: E402

    rules = load_rules(COMPLIANCE_CONFIGS / "lint_rules.json")
    engine = RuleEngine(rules)
    assert not any(f.is_blocking for f in engine.scan("关于 Web3 的海外科普介绍"))

    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "narration.txt").write_text("第一句测试钩子。\n最后一句合规提示。\n", encoding="utf-8")
    (tmp_path / "episode.json").write_text(json.dumps({"template": "sticker", "title": "测试科普"}, ensure_ascii=False), encoding="utf-8")
    pkg_path = msp.generate_episode_package(tmp_path, sync_publish_md=False)
    content = pkg_path.read_text(encoding="utf-8")
    publishable_body = content.split("## 🛡️")[0]
    assert "web3" not in publishable_body.lower()
    assert msp.audit_package_file(pkg_path)["passed"] is True
