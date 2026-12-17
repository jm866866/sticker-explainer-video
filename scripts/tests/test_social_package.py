#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Optional integration tests with external social-publish-pack / biqiaobao-script-writer skills.

All tests are skipped automatically when the optional skills are not installed,
so a fresh open-source clone passes with zero failures.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
TOOLS_DIR = REPO_ROOT / "scripts" / "tools"
RUN_TOOL = REPO_ROOT / "scripts" / "run_tool.py"


def _skill_scripts(env_var: str, skill_name: str) -> pathlib.Path:
    base = os.environ.get(env_var, "").strip()
    root = pathlib.Path(base).expanduser() if base else pathlib.Path.home() / ".agents" / "skills" / skill_name
    return root / "scripts"


SOCIAL_SCRIPTS = _skill_scripts("SOCIAL_PUBLISH_PACK_SKILL_DIR", "social-publish-pack")
COMPLIANCE_SCRIPTS = _skill_scripts("BIQIAOBAO_SCRIPT_WRITER_DIR", "biqiaobao-script-writer") / "compliance"
HAS_SOCIAL = (SOCIAL_SCRIPTS / "social_package.py").is_file()
HAS_COMPLIANCE = (COMPLIANCE_SCRIPTS / "lint_rules_loader.py").is_file()

if HAS_SOCIAL:
    if str(SOCIAL_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SOCIAL_SCRIPTS))
    import social_package as sp  # noqa: E402
else:
    sp = None

pytestmark = pytest.mark.skipif(
    not HAS_SOCIAL, reason="可选外部技能 social-publish-pack 未安装"
)


def _make_valid_platforms() -> dict:
    return {
        "douyin": {
            "title": "一分钟看懂自动定价机制",
            "body": "价格大涨四倍后，自动柜台为啥反而缩水？",
            "tags": ["知识科普", "机制图解", "商业真相"],
        },
        "kuaishou": {
            "text": "一集动画看懂自动定价机制 价格大涨后库存怎么变化 #知识科普 #机制图解 #商业真相",
        },
        "xiaohongshu": {
            "title": "一图看懂自动定价机制",
            "body": (
                "把自动定价柜台的运转规则拆成三步：\n"
                "1. 固定乘积：两种库存数量相乘恒定不变\n"
                "2. 价差触发：外盘大涨时柜台仍按旧价报价\n"
                "3. 结果复盘：抽成小钱难抵库存缩水，操作前先算清成本"
            ),
            "tags": ["知识科普", "机制图解", "商业真相", "避坑指南"],
        },
        "bilibili": {
            "title": "【知识小实验】一集动画拆清自动定价柜台的运转机制与库存损耗",
            "intro": (
                "从常见的库存定价场景切入，用动画图解一步步拆清恒定乘积规则的运转方式。"
                "外盘价格剧烈波动时，自动报价为何会被搬砖客迅速抹平价差？"
                "视频内容仅作技术与知识科普，不构成任何投资建议。"
            ),
            "tags": ["知识科普", "机制图解", "商业真相", "避坑指南"],
            "tags_raw": "知识科普,机制图解,商业真相,避坑指南",
        },
        "shipinhao": {
            "short_title": "看懂自动定价机制图解",
            "desc": "一集图解看清自动柜台库存变化与防坑要点。",
            "tags": ["知识科普", "机制图解", "商业真相", "避坑指南"],
        },
    }


def _create_episode_dir(tmp_path: pathlib.Path, *, template: str = "sticker", title: str = "无常损失机制") -> pathlib.Path:
    (tmp_path / "assets").mkdir(parents=True, exist_ok=True)
    (tmp_path / "assets" / "narration.txt").write_text(
        "十个汉堡和一百枚金币放进自动柜台。\n外盘涨到四十之后账面却缩水了一百。\n操作前先算清抽成能不能盖过价差损耗。\n",
        encoding="utf-8",
    )
    (tmp_path / "episode.json").write_text(
        json.dumps({"template": template, "title": title, "outputName": "demo.mp4"}, ensure_ascii=False),
        encoding="utf-8",
    )
    return tmp_path


@pytest.mark.parametrize("template,title", [("sticker", "自动定价机制")])
def test_default_generation_domestic_five_platforms_and_roundtrip(tmp_path, template, title):
    ep = _create_episode_dir(tmp_path, template=template, title=title)
    out_file = sp.generate_episode_package(ep, sync_publish_md=True)
    assert out_file.is_file()
    assert (ep / "publish.md").is_file()

    md = out_file.read_text(encoding="utf-8")
    publishable_body = md.split("## 🛡️")[0]
    for overseas in ("tiktok", "instagram", "facebook", "youtube"):
        assert overseas not in md.lower()
    assert "web3" not in publishable_body.lower()

    report = sp.audit_package_file(out_file)
    assert report["passed"] is True, report["errors"]
    assert set(report["parsed"].keys()) == set(sp.DOMESTIC_PLATFORMS)
    assert report["parsed"]["douyin"]["body"] == ""
    assert "#" not in report["parsed"]["bilibili"]["tags_raw"]
    assert "," in report["parsed"]["bilibili"]["tags_raw"]


def test_template_publish_md_files_pass_roundtrip_audit():
    for tpl in ("sticker",):
        tpl_pub = REPO_ROOT / "scripts" / "templates" / tpl / "publish.md"
        report = sp.audit_package_file(tpl_pub)
        assert report["passed"] is True, f"{tpl}/publish.md failed audit: {report['errors']}"


@pytest.mark.skipif(not HAS_COMPLIANCE, reason="可选外部技能 biqiaobao-script-writer 未安装")
def test_run_tool_social_package_and_lint_rules_loader_roundtrip(tmp_path):
    ep = _create_episode_dir(tmp_path)
    cfg_json = tmp_path / "platforms.json"
    cfg_json.write_text(json.dumps(_make_valid_platforms(), ensure_ascii=False), encoding="utf-8")

    proc_gen = subprocess.run(
        [sys.executable, str(RUN_TOOL), str(ep), "social_package", "--platforms-json", str(cfg_json), "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc_gen.returncode == 0, proc_gen.stdout + proc_gen.stderr
    out_file = ep / "out" / "发布文案包.md"
    assert out_file.is_file()

    proc1 = subprocess.run(
        [sys.executable, str(RUN_TOOL), str(ep), "make_social_package", "--audit", str(out_file), "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc1.returncode == 0, proc1.stdout + proc1.stderr
    assert json.loads(proc1.stdout)["passed"] is True

    proc2 = subprocess.run(
        [sys.executable, str(RUN_TOOL), str(ep), "lint_rules_loader", "--audit-social-package", str(out_file)],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc2.returncode == 0, proc2.stdout + proc2.stderr

    # 篡改后通过双入口拦截
    tampered_file = tmp_path / "tampered.md"
    tampered_file.write_text(
        out_file.read_text(encoding="utf-8").replace("看懂自动定价机制图解", " 看懂自动定价机制图解 "),
        encoding="utf-8",
    )
    proc_bad = subprocess.run(
        [sys.executable, str(RUN_TOOL), str(ep), "lint_rules_loader", "--audit-social-package", str(tampered_file)],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc_bad.returncode == 1
    assert "首尾禁止出现空格" in proc_bad.stdout or "首尾" in proc_bad.stdout


def test_no_duplicate_template_tools_or_globalized_locals_remain():
    for tpl in ("sticker",):
        assert not (REPO_ROOT / "scripts" / "templates" / tpl / "tools").exists()
    assert not (REPO_ROOT / "scripts" / "templates" / "paper-news").exists()
    for removed in (
        "lint_rules.json",
        "compliance_rules.py",
        "lint_rules_loader.py",
        "make_social_package.py",
        "hf_render.py",
        "contact_sheet.py",
        "verify.py",
        "gen_clipping_index.py",
    ):
        assert not (TOOLS_DIR / removed).exists(), f"不应保留已全局化或已废止副本: {removed}"
