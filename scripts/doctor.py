#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""doctor.py — 环境健康体检（跨平台，开箱可用性自检）。

设计原则：本仓开箱即可运行；硬性要求只有 Python >= 3.10 与 Pillow。
其余（ffmpeg / ffprobe / Node.js / HyperFrames CLI / 本地媒体资产 /
可选外部技能）缺失时只打印 OPTIONAL 提示，绝不改变退出码。

用法：
  python scripts/doctor.py
"""
from __future__ import annotations

import importlib.util
import os
import pathlib
import shutil
import subprocess
import sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
LIB_DIR = SCRIPTS_DIR / "lib"
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))
try:
    from _env_loader import load_repo_env  # noqa: E402
    load_repo_env(REPO_ROOT)
except Exception:  # noqa: BLE001
    pass

# (环境变量名, 技能目录名, 中文说明)
OPTIONAL_SKILLS = (
    ("BIQIAOBAO_SCRIPT_WRITER_DIR", "biqiaobao-script-writer", "写稿/合规词库技能"),
    ("BIQIAOBAO_COVER_GENERATOR_DIR", "biqiaobao-cover-generator", "封面契约技能"),
    ("SOCIAL_PUBLISH_PACK_SKILL_DIR", "social-publish-pack", "多平台发布文案技能"),
    ("VOICE_CLONE_TTS_SKILL_DIR", "voice-clone-tts", "外部配音技能"),
    ("HYPERFRAMES_RENDER_VERIFY_DIR", "hyperframes-render-verify", "HyperFrames 渲染验收技能"),
)


def _optional_skill_dir(env_var: str, skill_name: str) -> pathlib.Path:
    env_val = os.environ.get(env_var, "").strip()
    if env_val:
        return pathlib.Path(env_val).expanduser()
    return pathlib.Path.home() / ".agents" / "skills" / skill_name


def _which_version(exe: str) -> str | None:
    try:
        res = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=10)
    except Exception:  # noqa: BLE001
        return None
    if res.returncode != 0:
        return None
    lines = (res.stdout or res.stderr or "").strip().splitlines()
    return lines[0][:96] if lines else exe


def _node_version() -> str | None:
    try:
        res = subprocess.run(["node", "-v"], capture_output=True, text=True, timeout=10)
    except Exception:  # noqa: BLE001
        return None
    if res.returncode != 0:
        return None
    return res.stdout.strip().lstrip("v") or None


def _dir_file_count(root: pathlib.Path, suffixes: tuple[str, ...] | None = None) -> int:
    if not root.is_dir():
        return 0
    count = 0
    for p in root.rglob("*"):
        if not p.is_file() or p.name == ".gitkeep":
            continue
        if suffixes is None or p.suffix.lower() in suffixes:
            count += 1
    return count


def _pillow_version() -> str | None:
    if importlib.util.find_spec("PIL") is None:
        return None
    try:
        import PIL  # noqa: F401
        return str(getattr(PIL, "__version__", "unknown"))
    except Exception:  # noqa: BLE001
        return None


def run_doctor() -> bool:
    """执行全链路体检。返回 True=硬性要求满足，False=硬性要求未满足。"""
    print("=" * 72)
    print("sticker-explainer-video · 环境健康体检 (Doctor)")
    print("=" * 72)

    hard_ok = True

    # 1. 运行时环境（硬性）
    print("\n[1/6] 运行时环境 (Runtime)")
    py_ver = sys.version.split()[0]
    py_ok = sys.version_info[:2] >= (3, 10)
    print(f"  • Python  : v{py_ver} " + ("OK  (>= 3.10)" if py_ok else "FAIL  需要 Python >= 3.10"))
    if not py_ok:
        hard_ok = False
    pil_ver = _pillow_version()
    if pil_ver is None:
        print("  • Pillow  : FAIL  未安装（pip install -r scripts/requirements.txt）")
        hard_ok = False
    else:
        print(f"  • Pillow  : {pil_ver} OK")

    # 2. 音视频工具（可选）
    print("\n[2/6] 音视频工具 (FFmpeg / FFprobe)")
    for exe in ("ffmpeg", "ffprobe"):
        ver = _which_version(exe)
        if ver:
            print(f"  • {exe} : OK  {ver}")
        else:
            print(f"  • {exe} : OPTIONAL  未安装（时间轴对齐 / 预览 GIF / 渲染环节需要，可后装）")

    # 3. 渲染与脚本运行时（可选）
    print("\n[3/6] 渲染与脚本运行时 (Node.js / HyperFrames CLI)")
    nver = _node_version()
    if nver:
        print(f"  • Node.js : OK  v{nver}")
    else:
        print("  • Node.js : OPTIONAL  未安装（仅 HyperFrames 渲染环节需要）")
    hf_which = shutil.which("hyperframes")
    hf_cli = pathlib.Path.home() / ".agents" / "skills" / "hyperframes" / "scripts" / "plugin-cli.mjs"
    if hf_which:
        print(f"  • HyperFrames CLI : OK  {hf_which}")
    elif hf_cli.is_file():
        print(f"  • HyperFrames CLI : OK  {hf_cli}")
    else:
        print("  • HyperFrames CLI : OPTIONAL  未安装（可选；可用 npx hyperframes 或自有渲染流程替代）")

    # 4. 本地媒体资产（可选，用户自备）
    print("\n[4/6] 本地媒体资产 (assets/)")
    assets = REPO_ROOT / "assets"
    font_count = _dir_file_count(assets / "fonts", (".ttf", ".otf", ".ttc", ".woff2"))
    if font_count:
        print(f"  • assets/fonts/    : OK  {font_count} 个字体文件")
    else:
        print("  • assets/fonts/    : OPTIONAL  暂无字体（将回退系统字体或 Pillow 默认字体，可放入开源中文字体）")
    sticker_count = _dir_file_count(assets / "stickers", (".png", ".webp", ".jpg", ".jpeg"))
    if sticker_count:
        print(f"  • assets/stickers/ : OK  {sticker_count} 个贴纸文件")
    else:
        print("  • assets/stickers/ : OPTIONAL  暂无贴纸素材（按 assets/README.md 自备）")
    audio_count = _dir_file_count(assets / "audio", (".wav", ".mp3", ".m4a"))
    if audio_count:
        print(f"  • assets/audio/    : OK  {audio_count} 个音频文件")
    else:
        print("  • assets/audio/    : OPTIONAL  暂无 BGM / SFX（按 assets/README.md 自备）")

    # 5. 可选外部技能
    print("\n[5/6] 可选外部技能 (环境变量见 .env.example)")
    for env_var, skill_name, label in OPTIONAL_SKILLS:
        skill_dir = _optional_skill_dir(env_var, skill_name)
        if skill_dir.is_dir():
            print(f"  • {label} ({skill_name}) : OK  {skill_dir}")
        else:
            print(f"  • {label} ({skill_name}) : OPTIONAL  未安装或未配置 {env_var}")

    # 6. 仓库结构
    print("\n[6/6] 仓库结构")
    template = SCRIPTS_DIR / "templates" / "sticker"
    print("  • 模板 scripts/templates/sticker : " + ("OK" if template.is_dir() else "OPTIONAL  缺少模板目录"))
    demo = REPO_ROOT / "examples" / "minimal-demo"
    print("  • 示例 examples/minimal-demo     : " + ("OK" if demo.is_dir() else "OPTIONAL  未提供示例目录"))

    print("\n" + "=" * 72)
    if hard_ok:
        print("结论: 硬性要求满足，开箱可用（可选依赖见上方 OPTIONAL 提示）。")
    else:
        print("结论: 硬性要求未满足（需要 Python >= 3.10 与 Pillow），请先修复。")
    print("=" * 72)
    return hard_ok


if __name__ == "__main__":
    sys.exit(0 if run_doctor() else 1)
