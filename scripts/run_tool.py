#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""单一真身工具统一调度入口（零拷贝调用 scripts/tools/*.py）。

用法：
  python scripts/run_tool.py <slug-or-episode-dir> <tool> [args...]

示例：
  python scripts/run_tool.py --list
  python scripts/run_tool.py output/2026-01-01-compound-interest lint_episode
  python scripts/run_tool.py output/2026-01-01-compound-interest split_stickers --force
  python scripts/run_tool.py output/2026-01-01-compound-interest make_cover --skip-gif
  python scripts/run_tool.py output/2026-01-01-compound-interest hf_render check --compact   # 可选外部技能
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "scripts" / "tools"
LIB_DIR = REPO_ROOT / "scripts" / "lib"
OUTPUT_DIR = REPO_ROOT / "output"
_GLOBAL_SKILLS = pathlib.Path.home() / ".agents" / "skills"

if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))
try:
    from _env_loader import load_repo_env  # noqa: E402
    load_repo_env(REPO_ROOT)
except Exception:  # noqa: BLE001
    pass


def _global_tool_map() -> dict[str, pathlib.Path]:
    """可选外部技能工具映射；对应的外部技能目录不存在时这些条目自然不可用。"""
    hf_dir = pathlib.Path(
        os.environ.get("HYPERFRAMES_RENDER_VERIFY_DIR")
        or str(_GLOBAL_SKILLS / "hyperframes-render-verify")
    ).expanduser()
    sp_dir = pathlib.Path(
        os.environ.get("SOCIAL_PUBLISH_PACK_SKILL_DIR")
        or os.environ.get("CN_SOCIAL_PACKAGE_SKILL_DIR")
        or str(_GLOBAL_SKILLS / "social-publish-pack")
    ).expanduser()
    bsw_dir = pathlib.Path(
        os.environ.get("BIQIAOBAO_SCRIPT_WRITER_DIR")
        or str(_GLOBAL_SKILLS / "biqiaobao-script-writer")
    ).expanduser()
    return {
        "hf_render": hf_dir / "scripts" / "hf_render.py",
        "verify": hf_dir / "scripts" / "verify_delivery.py",
        "verify_delivery": hf_dir / "scripts" / "verify_delivery.py",
        "contact_sheet": hf_dir / "scripts" / "contact_sheet.py",
        "make_social_package": sp_dir / "scripts" / "social_package.py",
        "social_package": sp_dir / "scripts" / "social_package.py",
        "lint_rules_loader": bsw_dir / "scripts" / "compliance" / "lint_rules_loader.py",
        "compliance_rules": bsw_dir / "scripts" / "compliance" / "compliance_rules.py",
    }


def list_tools() -> list[str]:
    names = {
        p.stem
        for p in TOOLS_DIR.glob("*.py")
        if p.stem not in ("episode_config", "compliance_rules", "contact_sheet")
    }
    for name, gpath in _global_tool_map().items():
        if name not in ("compliance_rules", "contact_sheet") and gpath.is_file():
            names.add(name)
    return sorted(names)


def resolve_tool_path(tool_name: str) -> pathlib.Path | None:
    stem = tool_name[:-3] if tool_name.endswith(".py") else tool_name
    g_cand = _global_tool_map().get(stem)
    if g_cand is not None and g_cand.is_file():
        return g_cand
    local_cand = TOOLS_DIR / f"{stem}.py"
    if local_cand.is_file():
        return local_cand
    return None


def resolve_target_dir(spec: str) -> pathlib.Path:
    cand = pathlib.Path(spec)
    if cand.is_dir() and (cand / "episode.json").is_file():
        return cand.resolve()
    by_slug = OUTPUT_DIR / spec
    if by_slug.is_dir() and (by_slug / "episode.json").is_file():
        return by_slug.resolve()
    if cand.is_dir():
        return cand.resolve()
    if by_slug.is_dir():
        return by_slug.resolve()
    raise SystemExit(
        f"找不到剧集目录: {spec}（已检查 {cand} 与 {by_slug}）"
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__.strip())
        print("\n可用工具:", ", ".join(list_tools()))
        return 0
    if args[0] == "--list":
        for name in list_tools():
            print(name)
        return 0
    if len(args) < 2:
        raise SystemExit("用法: python scripts/run_tool.py <slug-or-dir> <tool> [args...]")

    ep_dir = resolve_target_dir(args[0])
    tool_name = args[1]
    tool_path = resolve_tool_path(tool_name)
    if tool_path is None:
        raise SystemExit(f"未找到真身工具: {TOOLS_DIR / tool_name}（可用: {', '.join(list_tools())}）")

    env = os.environ.copy()
    env["EPISODE_DIR"] = str(ep_dir)
    proc = subprocess.run(
        [sys.executable, str(tool_path), *args[2:]],
        cwd=str(ep_dir),
        env=env,
    )
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
