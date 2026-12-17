#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for init_episode narration resolution and timeline building.

Covers: audio-first from raw/, --skip-tts scaffold, mock external TTS,
actionable failure when no audio/skill is available, manual-mode fail-fast,
and build_timeline BGM tiling/idempotency.
"""
import json
import pathlib
import shutil
import subprocess
import sys
from unittest.mock import patch

import pytest

ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent.parent
PIPELINE_DIR = ROOT_DIR / "scripts" / "pipeline"
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

import init_episode as ie  # noqa: E402

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
requires_ffmpeg = pytest.mark.skipif(
    not HAS_FFMPEG, reason="需要本机安装 ffmpeg / ffprobe 才能生成真实测试音频"
)


def _make_wav(path: pathlib.Path, dur: float = 1.4) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}", "-ar", "44100", "-ac", "1", str(path)],
        capture_output=True,
        check=True,
    )


def _make_mp3(path: pathlib.Path, dur: float = 1.4) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}", "-c:a", "libmp3lame", "-b:a", "128k", str(path)],
        capture_output=True,
        check=True,
    )


def _write_raw(tmp_path, slug, lines=("第一句测试。", "第二句测试。")):
    raw_dir = tmp_path / "raw"
    out_dir = tmp_path / "output"
    topic = raw_dir / slug
    topic.mkdir(parents=True)
    (topic / "文案.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return raw_dir, out_dir, topic


def test_init_episode_skip_tts_scaffold_without_audio(tmp_path, monkeypatch):
    slug = "2026-01-01-skip-tts"
    raw_dir, out_dir, topic = _write_raw(tmp_path, slug)

    monkeypatch.setattr(ie, "RAW_DIR", raw_dir)
    monkeypatch.setattr(ie, "OUTPUT_ROOT", out_dir)

    with (
        patch.object(ie, "resolve_or_synthesize_narration") as mock_tts,
        monkeypatch.context() as m,
    ):
        m.setattr(sys, "argv", ["init_episode.py", "--slug", slug, "--template", "sticker", "--title", "骨架测试", "--skip-tts"])
        rc = ie.main()

    assert rc == 0
    mock_tts.assert_not_called()
    ep = out_dir / slug
    cfg = json.loads((ep / "episode.json").read_text(encoding="utf-8"))
    assert cfg["audioSource"] == "skipped"
    assert cfg["bgm"] == "assets/audio/bgm/bgm_main.wav"
    assert not (ep / "assets" / "audio" / "narration.mp3").exists()
    assert not (ep / "out" / "timeline.json").exists()
    assert (ep / "project" / "index.html").is_file()
    # 事实卡随 raw/ 一起复制到 work/，且 raw/ 保持未写脏
    assert [p.name for p in topic.iterdir()] == ["文案.txt"]


@requires_ffmpeg
def test_init_episode_audio_first_uses_existing_nested_audio(tmp_path, monkeypatch):
    slug = "2026-01-01-audio-first"
    raw_dir = tmp_path / "raw"
    out_dir = tmp_path / "output"
    topic = raw_dir / slug
    sub = topic / "clips"
    sub.mkdir(parents=True)
    (topic / "文案.txt").write_text("第一句测试。\n第二句测试。\n", encoding="utf-8")
    _make_mp3(sub / "narration.mp3", 2.4)
    (sub / "narration.srt").write_text(
        "1\n00:00:00,000 --> 00:00:01,100\n第一句测试\n\n"
        "2\n00:00:01,200 --> 00:00:02,400\n第二句测试\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(ie, "RAW_DIR", raw_dir)
    monkeypatch.setattr(ie, "OUTPUT_ROOT", out_dir)

    with (
        patch.object(ie, "resolve_or_synthesize_narration") as mock_tts,
        monkeypatch.context() as m,
    ):
        m.setattr(sys, "argv", ["init_episode.py", "--slug", slug, "--template", "sticker", "--title", "音频优先测试"])
        rc = ie.main()

    assert rc == 0
    mock_tts.assert_not_called()
    ep = out_dir / slug
    cfg = json.loads((ep / "episode.json").read_text(encoding="utf-8"))
    assert cfg["audioSource"] == "existing-audio"
    assert cfg["audio"] == "assets/audio/narration.mp3"
    assert (ep / "assets" / "audio" / "narration.mp3").is_file()
    assert (ep / "assets" / "narration.srt").is_file()
    assert (ep / "out" / "timeline.json").is_file()
    idx_html = (ep / "project" / "index.html").read_text(encoding="utf-8")
    assert 'id="narration"' in idx_html


@requires_ffmpeg
def test_init_episode_external_tts_mock_and_speaker_arg(tmp_path, monkeypatch):
    slug = "2026-01-01-external-tts"
    raw_dir, out_dir, topic = _write_raw(tmp_path, slug)

    monkeypatch.setattr(ie, "RAW_DIR", raw_dir)
    monkeypatch.setattr(ie, "OUTPUT_ROOT", out_dir)

    def fake_tts(**kwargs):
        assert kwargs["speaker"] == "narrator"
        assert kwargs["speed"] == 1.15
        assert kwargs["gap_sec"] == 0.12
        assert kwargs["trim_silence"] is True
        assert kwargs["loudnorm"] is True
        _make_mp3(pathlib.Path(kwargs["out_audio"]), 2.8)
        pathlib.Path(kwargs["out_srt"]).write_text(
            "1\n00:00:00,000 --> 00:00:01,300\n第一句测试。\n\n"
            "2\n00:00:01,500 --> 00:00:02,800\n第二句测试。\n",
            encoding="utf-8",
        )
        return {
            "status": "success",
            "mode": "external",
            "speaker": kwargs["speaker"],
            "audio": str(kwargs["out_audio"]),
            "srt": str(kwargs["out_srt"]),
        }

    with (
        patch.object(ie, "resolve_or_synthesize_narration", side_effect=fake_tts),
        monkeypatch.context() as m,
    ):
        m.setattr(sys, "argv", ["init_episode.py", "--slug", slug, "--template", "sticker", "--title", "外部配音测试", "--speaker", "narrator"])
        rc = ie.main()

    assert rc == 0
    ep = out_dir / slug
    cfg = json.loads((ep / "episode.json").read_text(encoding="utf-8"))
    assert cfg["audioSource"] == "external-tts"
    assert cfg["bgm"] == "assets/audio/bgm/bgm_main.wav"
    assert (ep / "assets" / "audio" / "narration.mp3").is_file()
    assert (ep / "assets" / "narration.srt").is_file()
    assert (ep / "out" / "timeline.json").is_file()
    idx_html = (ep / "project" / "index.html").read_text(encoding="utf-8")
    assert 'id="narration"' in idx_html
    assert [p.name for p in topic.iterdir()] == ["文案.txt"]


def test_init_episode_missing_audio_without_skill_raises_actionable_error(tmp_path, monkeypatch):
    slug = "2026-01-01-no-audio"
    raw_dir, out_dir, _topic = _write_raw(tmp_path, slug)

    monkeypatch.setattr(ie, "RAW_DIR", raw_dir)
    monkeypatch.setattr(ie, "OUTPUT_ROOT", out_dir)

    with (
        patch.object(ie, "resolve_or_synthesize_narration", None),
        monkeypatch.context() as m,
    ):
        m.setattr(sys, "argv", ["init_episode.py", "--slug", slug])
        with pytest.raises(RuntimeError) as excinfo:
            ie.main()

    message = str(excinfo.value)
    assert "audio.mp3" in message
    assert "--skip-tts" in message
    assert "VOICE_CLONE_TTS_SKILL_DIR" in message
    assert not (out_dir / slug).exists()


def test_init_episode_external_tts_failure_leaves_no_partial_dir(tmp_path, monkeypatch):
    slug = "2026-01-01-tts-fail"
    raw_dir, out_dir, _topic = _write_raw(tmp_path, slug)

    monkeypatch.setattr(ie, "RAW_DIR", raw_dir)
    monkeypatch.setattr(ie, "OUTPUT_ROOT", out_dir)

    with (
        patch.object(ie, "resolve_or_synthesize_narration", side_effect=RuntimeError("TTS unavailable")),
        monkeypatch.context() as m,
    ):
        m.setattr(sys, "argv", ["init_episode.py", "--slug", slug])
        with pytest.raises(RuntimeError, match="TTS unavailable"):
            ie.main()

    assert not (out_dir / slug).exists()


def test_init_episode_manual_mode_fails_cleanly_when_no_audio(tmp_path, monkeypatch):
    slug = "2026-01-01-manual-required"
    raw_dir, out_dir, _topic = _write_raw(tmp_path, slug)

    monkeypatch.setattr(ie, "RAW_DIR", raw_dir)
    monkeypatch.setattr(ie, "OUTPUT_ROOT", out_dir)
    monkeypatch.setattr(sys, "argv", ["init_episode.py", "--slug", slug, "--audio-source", "manual"])

    with pytest.raises(SystemExit, match="缺少手录音频"):
        ie.main()
    assert not (out_dir / slug).exists()


@requires_ffmpeg
def test_build_timeline_bgm_idempotent_and_tiles_long_episode(tmp_path):
    tools_dir = ROOT_DIR / "scripts" / "tools"
    if str(tools_dir) not in sys.path:
        sys.path.insert(0, str(tools_dir))
    import build_timeline as bt  # noqa: E402

    ep = tmp_path / "ep_long_bgm"
    (ep / "project").mkdir(parents=True)
    (ep / "assets" / "audio" / "bgm").mkdir(parents=True)
    (ep / "assets" / "audio" / "narration.mp3").write_bytes(b"fake")
    _make_wav(ep / "assets" / "audio" / "bgm" / "bgm_main.wav", dur=2.0)
    idx_file = ep / "project" / "index.html"
    idx_file.write_text(
        '<div id="root" data-composition-id="main" data-start="0" data-duration="9" data-width="1920" data-height="1080" data-fps="30">\n'
        '<!-- AUDIO_SLOT -->\n</div>',
        encoding="utf-8",
    )

    old_root = bt.ROOT
    try:
        bt.ROOT = ep
        payload = {
            "template": "sticker",
            "title": "长剧集BGM测试",
            "width": 1920,
            "height": 1080,
            "fps": 30,
            "audio": "assets/audio/narration.mp3",
            "bgm": "assets/audio/bgm/bgm_main.wav",
            "duration": 4.5,
        }
        bt.sync_hyperframes_index(payload)
        first = idx_file.read_text(encoding="utf-8")
        # 2.0s bgm 覆盖 4.5s 视频应拆成 3 段无缝续播且只计 1 次幂等写入
        assert first.count('id="bgm-main"') == 1
        assert first.count('id="bgm-main-2"') == 1
        assert first.count('id="bgm-main-3"') == 1
        assert 'data-fade-in="0.4"' in first
        assert 'data-fade-out="1.6"' in first

        bt.sync_hyperframes_index(payload)
        second = idx_file.read_text(encoding="utf-8")
        assert second == first
    finally:
        bt.ROOT = old_root
