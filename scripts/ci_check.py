#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""仓库 CI 门禁：py_compile / pytest / lint_episodes / repo_hygiene 四道闸。

用法：
  python scripts/ci_check.py [--json]

退出码：四道闸全部通过为 0，否则为 1。
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import py_compile
import re
import subprocess
import sys

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
TESTS_DIR = SCRIPTS_DIR / "tests"
GALLERY_PATH = REPO_ROOT / "output" / "GALLERY.md"
TEMPLATE_DIR = SCRIPTS_DIR / "templates" / "sticker"
IGNORE_FILES = (".aiignore", ".claudeignore", ".cursorignore")

ACCEPTED_STATUS = "已验收模板"
KNOWN_STATUSES = ("已验收模板", "待确认", "已废弃")
NESTED_ENV = "CI_CHECK_NESTED"

sys.path.insert(0, str(SCRIPTS_DIR / "tools"))

from lint_episode import lint_episode  # noqa: E402


def parse_gallery(repo_root: pathlib.Path) -> list[dict]:
    """解析 output/GALLERY.md 的 Markdown 表格，返回每行的 slug / 架构 / 状态。

    只认带表头分隔线（``| :--- |``）的表格行；``status`` 取自「状态」列，
    并把 ``**已验收模板**`` 这类加粗标记归一化为纯文本。
    """
    gallery = pathlib.Path(repo_root) / "output" / "GALLERY.md"
    if not gallery.is_file():
        return []

    lines = gallery.read_text(encoding="utf-8").splitlines()
    rows: list[dict] = []
    header: list[str] | None = None
    in_table = False

    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("|"):
            header, in_table = None, False
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            in_table = header is not None
            continue
        if header is None:
            header = cells
            continue
        if not in_table:
            continue
        record = dict(zip(header, cells))
        slug_cell = record.get("剧集 (`output/<slug>`)", "")
        slug_match = re.search(r"`([^`]+)`", slug_cell)
        arch_cell = record.get("架构代际", "")
        arch_match = re.search(r"`([^`]+)`", arch_cell)
        status_cell = next(
            (v for k, v in record.items() if k.startswith("状态")), ""
        )
        status = status_cell.replace("*", "").strip()
        rows.append(
            {
                "date": record.get("日期", ""),
                "slug": slug_match.group(1) if slug_match else "",
                "template": record.get("模板", "").strip("`"),
                "architecture": arch_match.group(1) if arch_match else arch_cell,
                "status": status,
                "note": record.get("备注", ""),
            }
        )
    return rows


def gate_py_compile() -> dict:
    """闸 1：编译 scripts/ 下所有 .py。"""
    failures: list[str] = []
    files = sorted(SCRIPTS_DIR.rglob("*.py"))
    for path in files:
        try:
            py_compile.compile(str(path), doraise=True)
        except py_compile.PyCompileError as exc:
            failures.append(f"{path.relative_to(REPO_ROOT).as_posix()}: {exc.msg}")
    return {
        "gate": "py_compile",
        "passed": not failures,
        "detail": f"编译 {len(files)} 个 .py 文件",
        "failures": failures,
    }


def _running_inside_pytest() -> bool:
    """True when this process was launched from within a pytest run.

    pytest sets ``PYTEST_CURRENT_TEST`` in the environment of every test, and it is
    inherited by subprocesses. Combined with the explicit ``CI_CHECK_NESTED`` marker
    this prevents ci_check → pytest → ci_check infinite recursion.
    """
    return os.environ.get(NESTED_ENV) == "1" or "PYTEST_CURRENT_TEST" in os.environ


def gate_pytest() -> dict:
    """闸 2：跑 scripts/tests。

    若本进程本身就在 pytest 里（测试调用本脚本），跳过本闸以避免无限递归。
    """
    if _running_inside_pytest():
        return {
            "gate": "pytest",
            "passed": True,
            "skipped": True,
            "detail": "嵌套运行（已在 pytest 中），跳过 pytest 闸以避免递归",
            "failures": [],
        }
    env = os.environ.copy()
    env[NESTED_ENV] = "1"
    proc = subprocess.run(
        # -p no:cacheprovider：嵌套 pytest 不在仓根留下 .pytest_cache
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "scripts/tests", "-q"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    tail = [ln for ln in output.strip().splitlines() if ln.strip()][-3:]
    return {
        "gate": "pytest",
        "passed": proc.returncode == 0,
        "skipped": False,
        "detail": " / ".join(tail) if tail else f"pytest 退出码 {proc.returncode}",
        "failures": [] if proc.returncode == 0 else tail,
    }


def gate_lint_episodes() -> dict:
    """闸 3：模板与 GALLERY.md 中所有「已验收模板」剧集必须通过 lint_episode。

    开源仓库没有 output/GALLERY.md 时仅体检模板，不判失败；若存在 GALLERY.md，
    则把其中状态为「已验收模板」的剧集一并纳入体检。
    """
    failures: list[str] = []
    targets: list[pathlib.Path] = [TEMPLATE_DIR]

    gallery = REPO_ROOT / "output" / "GALLERY.md"
    if gallery.is_file():
        rows = parse_gallery(REPO_ROOT)
        accepted = [r for r in rows if r["status"] == ACCEPTED_STATUS]
        for row in accepted:
            slug = row["slug"]
            if not slug:
                failures.append("GALLERY.md 中存在缺少 slug 的「已验收模板」行")
                continue
            ep_dir = REPO_ROOT / "output" / slug
            if not ep_dir.is_dir():
                failures.append(f"已验收剧集目录不存在: output/{slug}")
                continue
            targets.append(ep_dir)

    details: list[str] = []
    for target in targets:
        if not target.is_dir():
            failures.append(f"目录不存在: {target}")
            continue
        result = lint_episode(target)
        details.append(f"{target.name}: {'passed' if result['passed'] else 'failed'}")
        if not result["passed"]:
            for issue in result["errors"]:
                failures.append(
                    f"{target.name} {issue['rule_id']} {issue['file']}: {issue['message']}"
                )

    return {
        "gate": "lint_episodes",
        "passed": not failures,
        "detail": f"体检 {len(targets)} 个目录 -> {', '.join(details)}",
        "failures": failures,
    }


def _normalized_ignore_rules(path: pathlib.Path) -> list[str]:
    """读取忽略文件，返回去掉注释与空行后的规则列表。"""
    if not path.is_file():
        return []
    return [
        ln.strip()
        for ln in path.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]


def gate_repo_hygiene() -> dict:
    """闸 4：依赖目录、废弃模板与工具副本、三份忽略文件一致性。"""
    failures: list[str] = []

    node_modules = [REPO_ROOT / "node_modules"]
    node_modules.extend(sorted((SCRIPTS_DIR / "templates").glob("*/node_modules")))
    node_modules.extend(sorted((REPO_ROOT / "output").glob("*/node_modules")))
    for path in node_modules:
        if path.exists():
            failures.append(f"存在 node_modules/: {path.relative_to(REPO_ROOT).as_posix()}")

    if (SCRIPTS_DIR / "templates" / "paper-news").exists():
        failures.append("存在已废弃的 scripts/templates/paper-news")
    for path in sorted((SCRIPTS_DIR / "templates").glob("*/tools")):
        failures.append(f"模板内存在工具副本: {path.relative_to(REPO_ROOT).as_posix()}")

    rulesets = {name: _normalized_ignore_rules(REPO_ROOT / name) for name in IGNORE_FILES}
    for name, rules in rulesets.items():
        if not rules:
            failures.append(f"{name} 缺失或没有任何忽略规则")
    baseline_name, baseline = next(iter(rulesets.items()))
    for name, rules in rulesets.items():
        if name == baseline_name:
            continue
        if rules != baseline:
            failures.append(f"{name} 与 {baseline_name} 的忽略规则不一致")

    return {
        "gate": "repo_hygiene",
        "passed": not failures,
        "detail": f"检查 {len(IGNORE_FILES)} 份忽略文件与依赖/模板目录",
        "failures": failures,
    }


GATES = (gate_py_compile, gate_pytest, gate_lint_episodes, gate_repo_hygiene)


def run_all() -> dict:
    """依次跑完四道闸并汇总。"""
    results = [gate() for gate in GATES]
    return {
        "repo": str(REPO_ROOT),
        "passed": all(r["passed"] for r in results),
        "gates": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="仓库 CI 门禁")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args(argv)

    summary = run_all()
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        for gate in summary["gates"]:
            mark = "PASS" if gate["passed"] else "FAIL"
            print(f"[{mark}] {gate['gate']}: {gate['detail']}")
            for failure in gate["failures"]:
                print(f"       - {failure}")
        print("结论:", "ALL PASSED" if summary["passed"] else "FAILED")
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
