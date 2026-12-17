#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for scripts/pipeline/init_episode.py and unified skeleton paths."""
import json
import os
import pathlib
import subprocess
import sys
import unittest

PIPELINE_DIR = pathlib.Path(__file__).resolve().parent.parent / "pipeline"
sys.path.insert(0, str(PIPELINE_DIR))

import init_episode  # noqa: E402


def _optional_skill_scripts(env_var: str, skill_name: str) -> pathlib.Path:
    base = os.environ.get(env_var, "").strip()
    root = pathlib.Path(base).expanduser() if base else pathlib.Path.home() / ".agents" / "skills" / skill_name
    return root / "scripts"


class TestUnifiedSkeletonAndRouting(unittest.TestCase):
    def test_skeleton_paths_exist(self):
        self.assertEqual(init_episode.TEMPLATES, ("sticker",))
        self.assertTrue((init_episode.TEMPLATE_ROOT / "sticker").is_dir())
        self.assertTrue(init_episode.SCRIPTS_TOOLS.is_dir())
        self.assertTrue((init_episode.ASSETS_ROOT / "README.md").is_file())

    def test_detect_template_normal_paths(self):
        tpl_macro, info_macro = init_episode.detect_template(
            "央行宣布调整利率，对普通家庭的存款有什么影响。",
            title="利率机制科普",
            slug="2026-11-21-rate-macro",
        )
        self.assertEqual(tpl_macro, "sticker", info_macro)

        tpl_sticker, info_sticker = init_episode.detect_template(
            "用一个小实验拆解复利原理，看看时间如何让利息继续生息。",
            title="复利原理拆解",
            slug="2026-11-21-compound-interest",
        )
        self.assertEqual(tpl_sticker, "sticker", info_sticker)

    def test_detect_template_boundary_tie_and_cross_domain(self):
        tpl_tie, info_tie = init_episode.detect_template("一段完全中性的普通描述。", title="", slug="2026-11-21-neutral")
        self.assertEqual(tpl_tie, "sticker", info_tie)
        self.assertEqual(info_tie["paper_score"], info_tie["sticker_score"])
        self.assertEqual(info_tie["mode"], "fixed_single_template")

        tpl_cross, info_cross = init_episode.detect_template(
            "用图解拆解一笔交易里借走资产、操纵报价的机制与防御原理。",
            title="借贷机制拆解",
            slug="2026-11-21-flash-mechanism",
        )
        self.assertEqual(tpl_cross, "sticker", info_cross)

    def test_templates_default_to_landscape_1920x1080(self):
        for tpl in init_episode.TEMPLATES:
            tpl_dir = init_episode.TEMPLATE_ROOT / tpl
            cfg = json.loads((tpl_dir / "episode.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["width"], 1920, f"{tpl} width should default to 1920")
            self.assertEqual(cfg["height"], 1080, f"{tpl} height should default to 1080")
            self.assertGreaterEqual(cfg["subtitleMaxCharsPerLine"], 24, f"{tpl} subtitleMaxCharsPerLine too narrow for landscape")
            self.assertEqual(cfg["bgm"], "assets/audio/bgm/bgm_main.wav")
            # 校验 HyperFrames 原生模板结构，且模板内不再保留冗余 tools/ 物理副本
            self.assertTrue((tpl_dir / "project" / "hyperframes.json").is_file())
            self.assertTrue((tpl_dir / "project" / "compositions" / "chrome.html").is_file())
            self.assertTrue((tpl_dir / "project" / "compositions" / "captions.html").is_file())
            self.assertTrue((tpl_dir / "project" / "compositions" / "scene-01.html").is_file())
            self.assertFalse((tpl_dir / "tools").exists(), f"{tpl} 不应再保留冗余 tools/ 副本")

    def test_orientations_table(self):
        self.assertEqual(init_episode.ORIENTATIONS["landscape"], (1920, 1080))
        self.assertEqual(init_episode.ORIENTATIONS["portrait"], (1080, 1920))

    def test_resolve_speaker_priority(self):
        env_backup = os.environ.get("DEFAULT_TTS_SPEAKER")
        try:
            os.environ.pop("DEFAULT_TTS_SPEAKER", None)
            self.assertEqual(init_episode.resolve_speaker(None), "default")
            os.environ["DEFAULT_TTS_SPEAKER"] = "storyteller"
            self.assertEqual(init_episode.resolve_speaker(None), "storyteller")
            self.assertEqual(init_episode.resolve_speaker("narrator"), "narrator")
        finally:
            if env_backup is None:
                os.environ.pop("DEFAULT_TTS_SPEAKER", None)
            else:
                os.environ["DEFAULT_TTS_SPEAKER"] = env_backup

    def test_audio_source_constants_generalized(self):
        self.assertEqual(init_episode.AUDIO_SOURCE_EXISTING, "existing-audio")
        self.assertEqual(init_episode.AUDIO_SOURCE_MANUAL, "manual")
        self.assertEqual(init_episode.AUDIO_SOURCE_EXTERNAL, "external-tts")
        self.assertEqual(init_episode.AUDIO_SOURCE_SKIPPED, "skipped")
        self.assertEqual(init_episode.DEFAULT_BGM_REL, "assets/audio/bgm/bgm_main.wav")

    def test_init_episode_missing_slug_fails_cleanly(self):
        proc = subprocess.run(
            [sys.executable, str(PIPELINE_DIR / "init_episode.py"), "--slug", "__nonexistent_slug_test__"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("找不到投递目录", proc.stderr + proc.stdout)

    def test_verify_cues_supports_two_minute_deep_episode(self):
        verify_scripts = _optional_skill_scripts("HYPERFRAMES_RENDER_VERIFY_DIR", "hyperframes-render-verify")
        if not (verify_scripts / "verify_delivery.py").is_file():
            self.skipTest("可选外部技能 hyperframes-render-verify 未安装")
        sys.path.insert(0, str(verify_scripts))
        try:
            import verify_delivery  # noqa: E402
        finally:
            if str(verify_scripts) in sys.path:
                sys.path.remove(str(verify_scripts))
        cues = verify_delivery.build_cues({}, 115.0)
        self.assertGreaterEqual(len(cues), 10)
        self.assertTrue(all(0 <= t < 115.0 for t in cues))
        self.assertAlmostEqual(cues[-1], 114.8, places=2)

    def test_optional_npc_sheet_constant_and_sticker_signal(self):
        self.assertEqual(init_episode.OPTIONAL_NPC_SHEET, "char_npc")
        self.assertFalse(hasattr(init_episode, "STICKER_STRONG"))
        tpl, info = init_episode.detect_template(
            "一群围观路人当面拆解了自动定价机制。",
            title="围观机制拆解",
            slug="2026-11-30-npc-demo",
        )
        self.assertEqual(tpl, "sticker", info)
        self.assertEqual(info["mode"], "fixed_single_template")


if __name__ == "__main__":
    unittest.main(verbosity=2)
