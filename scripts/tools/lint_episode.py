#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HyperFrames 剧集契约机械体检器（EP001-EP010）。

用法：
  python scripts/tools/lint_episode.py [--episode-dir PATH] [--json]
  python scripts/run_tool.py <slug> lint_episode [--json]

退出码：0 表示 passed（无 error），1 表示存在 error。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from html.parser import HTMLParser

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from episode_config import (  # noqa: E402
    resolve_episode_root,
    validate_episode_config,
)

DISCLAIMER_TEXT = "内容仅作科普，不构成任何投资建议"

ALLOWED_FONT_FILES = frozenset(
    {
        "NotoSansSC-Bold.otf",
        "NotoSansSC-Regular.otf",
        "SourceHanSerifSC-Heavy.ttf",
        "CascadiaMono.ttf",
    }
)

CSS_GENERIC_FAMILIES = frozenset(
    {"sans-serif", "serif", "monospace", "system-ui", "inherit", "initial"}
)

EXTERNAL_FONT_HOSTS = ("fonts.googleapis.com", "fonts.gstatic.com")

# 这些对象的 .from(...) 是原生 JS 静态方法，不是 GSAP 补间。
NON_GSAP_FROM_RECEIVERS = frozenset(
    {
        "Array",
        "Uint8Array",
        "Uint16Array",
        "Uint32Array",
        "Int8Array",
        "Int16Array",
        "Int32Array",
        "Float32Array",
        "Float64Array",
        "Uint8ClampedArray",
        "BigInt64Array",
        "BigUint64Array",
        "Buffer",
    }
)

_SCRIPT_BLOCK_RE = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.S | re.I)
_STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>(.*?)</style\s*>", re.S | re.I)
_TAG_RE = re.compile(r"<([a-zA-Z][\w-]*)\b([^>]*)>", re.S)
_ATTR_RE = re.compile(r"([\w:-]+)\s*=\s*(['\"])(.*?)\2", re.S)
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_TWEEN_CALL_RE = re.compile(
    r"(?<![A-Za-z0-9_$])(?:gsap|tl|[A-Za-z_$][\w$]*)\.(?:to|fromTo|set)\s*\("
)
_FROM_CALL_RE = re.compile(
    r"(?<![A-Za-z0-9_$])(gsap|tl|[A-Za-z_$][\w$]*)\.from\s*\("
)
_FADE_TWEEN_RE = re.compile(
    r"(?<![A-Za-z0-9_$])(?:gsap|tl|[A-Za-z_$][\w$]*)\.(fromTo|to)\s*\("
)
_PAUSED_TIMELINE_RE = re.compile(
    r"gsap\.timeline\(\s*\{\s*['\"]?paused['\"]?\s*:\s*true\s*\}\s*\)"
)
_LERP_RE = re.compile(r"(?<![A-Za-z0-9_])lerp\s*\(")
_FONT_FACE_RE = re.compile(r"@font-face\s*\{(.*?)\}", re.S | re.I)
_URL_RE = re.compile(r"url\(\s*['\"]?([^'\")]+)", re.I)
_CHAR_IMG_RE = re.compile(
    r"<img\b[^>]*\bsrc\s*=\s*(['\"])([^'\"]*char_[^'\"]*\.png)\1", re.S | re.I
)
_SRC_ATTR_RE = re.compile(r"\bsrc\s*=\s*(['\"])(.*?)\1", re.S | re.I)
_SCENE_ID_RE = re.compile(r"^scene-\d+$")

# EP010：切分贴纸引用（母板 stem 走非贪婪，避免把数字后缀吞进 stem）
_SPLIT_STICKER_REF_RE = re.compile(
    r"assets/stickers/split/([a-zA-Z0-9_-]+?)_\d+\.(?:png|webp)"
)
TEMPLATE_PLACEHOLDER_TITLE = "新集标题 · 彩色贴纸风"
FORBIDDEN_TEMPLATE_PLACEHOLDERS = (
    "新集标题 · 彩色贴纸风",
    "STATE A → 100%",
    "STATE B → 结论",
)

# EP009：选择器里的 #id / .class 令牌
_SELECTOR_TOKEN_RE = re.compile(r"[#.][A-Za-z_][\w-]*")

_VOID_ELEMENTS = frozenset(
    {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }
)

RULE_TITLES = {
    "EP001": "episode.json 类型化 schema",
    "EP002": "HyperFrames 多场景骨架（禁旧 render.js 与 node_modules）",
    "EP003": "GSAP 仅 fromTo() 且时间轴 paused",
    "EP004": "严禁直接补间 .clip 元素",
    "EP005": "仅离线 @font-face 字体",
    "EP006": "合规免责角标与安全区边距",
    "EP007": "数据 SSOT model.js 且静态值禁 lerp()",
    "EP008": "分镜轨首尾相接且与 sceneGroups 对齐",
    "EP009": "角色交接防叠影与素材路径边界",
    "EP010": "引用贴纸落盘声明与模板占位符残留检查",
}


@dataclass(frozen=True)
class LintIssue:
    """单条机械体检结论。"""

    rule_id: str
    severity: str  # "error" | "warning"
    file: str
    message: str


class _Collector:
    """按规则号归集 issue，并记录每条规则是否被检查过。"""

    def __init__(self, ep_root: pathlib.Path) -> None:
        self.ep_root = ep_root
        self.issues: list[LintIssue] = []
        self.checked: set[str] = set()

    def add(self, rule_id: str, file: str, message: str, severity: str = "error") -> None:
        self.checked.add(rule_id)
        self.issues.append(LintIssue(rule_id, severity, self._rel(file), message))

    def mark(self, rule_id: str) -> None:
        self.checked.add(rule_id)

    def _rel(self, file: str) -> str:
        try:
            return pathlib.Path(file).resolve().relative_to(self.ep_root.resolve()).as_posix()
        except (ValueError, OSError):
            return str(file)

    def errors(self) -> list[LintIssue]:
        return [i for i in self.issues if i.severity == "error"]

    def warnings(self) -> list[LintIssue]:
        return [i for i in self.issues if i.severity == "warning"]


# --------------------------------------------------------------------------- #
# HTML / JS 解析辅助
# --------------------------------------------------------------------------- #


def _inline_script_blocks(text: str) -> list[str]:
    """返回所有无 src 属性的内联 <script> 正文。"""
    return [body for attrs, body in _SCRIPT_BLOCK_RE.findall(text) if "src=" not in attrs.lower()]


def _strip_script_blocks(text: str) -> str:
    return _SCRIPT_BLOCK_RE.sub("", text)


def _strip_js_comments(src: str) -> str:
    """去掉块注释与整行行注释，避免注释里的违禁写法造成误报。"""
    src = _BLOCK_COMMENT_RE.sub("", src)
    return "\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith("//"))


def _css_text(html: str) -> str:
    """取出 HTML 内联 <style> 正文（CSS 文件直接原样返回）。"""
    return "\n".join(_STYLE_BLOCK_RE.findall(html))


def _tag_attrs(html: str) -> list[tuple[str, dict[str, str]]]:
    """解析标签属性，返回 (tag, attrs) 列表（已剔除 <script> 正文）。"""
    out: list[tuple[str, dict[str, str]]] = []
    for tag, raw in _TAG_RE.findall(_strip_script_blocks(html)):
        out.append(
            (tag.lower(), {k.lower(): v for k, _q, v in _ATTR_RE.findall(raw)})
        )
    return out


def _clip_ids(html: str) -> list[str]:
    """返回所有 class 含 clip token 的元素的 id。"""
    ids: list[str] = []
    for _tag, attrs in _tag_attrs(html):
        classes = (attrs.get("class") or "").split()
        if "clip" in classes and attrs.get("id"):
            ids.append(attrs["id"])
    return ids


def _call_bodies(src: str, call_re: re.Pattern) -> list[str]:
    """按括号配平截取每次调用的实参正文。"""
    bodies: list[str] = []
    for m in call_re.finditer(src):
        i = m.end()
        depth = 1
        while i < len(src) and depth > 0:
            ch = src[i]
            if ch in "'\"":
                quote = ch
                i += 1
                while i < len(src) and src[i] != quote:
                    i += 2 if src[i] == "\\" else 1
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        bodies.append(src[m.end() : i])
    return bodies


def _tween_selectors(src: str) -> list[str]:
    """返回每次 GSAP 补间调用的首个字符串选择器。"""
    selectors: list[str] = []
    for body in _call_bodies(src, _TWEEN_CALL_RE):
        m = re.match(r"\s*(['\"])(.*?)\1", body, re.S)
        if m:
            selectors.append(m.group(2))
    return selectors


def _top_level_object_args(call_body: str) -> list[str]:
    """提取一次 JS 调用实参串里顶层的 ``{ ... }`` 对象字面量（花括号配平、跳过字符串）。

    只收集深度为 0 的对象，因此 ``{ attr: { "stroke-dashoffset": 0 } }`` 算一个对象，
    而 ``fromTo(targets, {…}, {…}, position)`` 会依次返回 fromVars 与 toVars。
    """
    objs: list[str] = []
    depth = 0
    start = -1
    i = 0
    n = len(call_body)
    while i < n:
        ch = call_body[i]
        if ch in "'\"":
            quote = ch
            i += 1
            while i < n and call_body[i] != quote:
                i += 2 if call_body[i] == "\\" else 1
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start >= 0:
                    objs.append(call_body[start : i + 1])
                    start = -1
        i += 1
    return objs


_OPACITY_TO_ZERO_RE = re.compile(r"\bopacity\s*:\s*0(?![\d.])")


def _has_fade_out_tween(src: str, valid_targets: set[str] | None = None) -> bool:
    """是否存在显式 ``opacity: 0`` 终态的退场交接补间。

    只认终态（toVars），入场 ``fromTo(el, { opacity: 0 }, { opacity: 1 })`` 的
    fromVars 不算退场，否则任何正常入场动画都会被误判成已交接，EP009 直接失效。

    传入 ``valid_targets`` 时，退场补间的选择器必须命中其中至少一个令牌
    （如 ``#s3-partA`` / ``#s1-char-a``），否则像 ``#s1-badge`` 这类与角色无关的
    元素退场会被误当成角色交接。
    """
    for method, body in zip(
        (m.group(1) for m in _FADE_TWEEN_RE.finditer(src)),
        _call_bodies(src, _FADE_TWEEN_RE),
    ):
        objs = _top_level_object_args(body)
        if method == "fromTo":
            # fromTo(selector, fromVars, toVars, ...) —— 只看 toVars，绝不看 fromVars
            if len(objs) < 2:
                continue
            to_vars = objs[1]
        else:
            # to(selector, toVars, ...)
            if not objs:
                continue
            to_vars = objs[0]
        if not _OPACITY_TO_ZERO_RE.search(to_vars):
            continue
        if valid_targets is None:
            return True
        selector_match = re.match(r"\s*(['\"])(.*?)\1", body, re.S)
        if selector_match and (
            set(_SELECTOR_TOKEN_RE.findall(selector_match.group(2))) & valid_targets
        ):
            return True
    return False


class _CharHandoffTargetParser(HTMLParser):
    """收集每个 ``<img src="...char_*.png">`` 自身与非 root/非 clip 祖先的 #id / .class 令牌。

    ``<script>`` / ``<style>`` 正文一律忽略；``#root`` 与任何 class 含 ``clip`` 的
    元素本身不贡献令牌（它们是场景容器，退场它们不等于角色交接）。
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.targets: set[str] = set()
        self._stack: list[tuple[str, set[str]]] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in ("script", "style"):
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        tokens = _element_tokens(attr_map)
        if tag == "img":
            src = attr_map.get("src", "")
            if re.search(r"char_[^'\"]*\.png$", src, re.I):
                self.targets |= tokens
                for _tag, ancestor_tokens in self._stack:
                    self.targets |= ancestor_tokens
        if tag not in _VOID_ELEMENTS:
            self._stack.append((tag, tokens))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self._skip_depth or tag in ("script", "style"):
            return
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag == "img":
            src = attr_map.get("src", "")
            if re.search(r"char_[^'\"]*\.png$", src, re.I):
                self.targets |= _element_tokens(attr_map)
                for _tag, ancestor_tokens in self._stack:
                    self.targets |= ancestor_tokens

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("script", "style"):
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth:
            return
        for idx in range(len(self._stack) - 1, -1, -1):
            if self._stack[idx][0] == tag:
                del self._stack[idx:]
                break


def _element_tokens(attrs: dict[str, str]) -> set[str]:
    """返回元素自身的 ``#id`` / ``.class`` 令牌；``#root`` 与含 ``clip`` 的元素不贡献。"""
    classes = (attrs.get("class") or "").split()
    if "clip" in classes:
        return set()
    tokens: set[str] = set()
    elem_id = (attrs.get("id") or "").strip()
    if elem_id and elem_id != "root":
        tokens.add(f"#{elem_id}")
    tokens.update(f".{c}" for c in classes if c != "clip")
    return tokens


def _char_handoff_targets(html: str) -> set[str]:
    """解析单个分镜，返回可作为「角色交接」退场目标的令牌集合。"""
    parser = _CharHandoffTargetParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # noqa: BLE001 —— 畸形 HTML 不应让整个体检崩溃
        return set()
    return parser.targets



# --------------------------------------------------------------------------- #
# 各条规则
# --------------------------------------------------------------------------- #


def _check_ep001(col: _Collector, ep_root: pathlib.Path) -> dict:
    col.mark("EP001")
    cfg_path = ep_root / "episode.json"
    if not cfg_path.is_file():
        col.add("EP001", cfg_path, "缺少 episode.json")
        return {}
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        col.add("EP001", cfg_path, f"episode.json 不是合法 JSON: {exc}")
        return {}
    for msg in validate_episode_config(cfg, ep_root):
        col.add("EP001", cfg_path, msg)
    return cfg if isinstance(cfg, dict) else {}


def _check_ep002(col: _Collector, ep_root: pathlib.Path) -> None:
    col.mark("EP002")
    project = ep_root / "project"
    required = [
        project / "hyperframes.json",
        project / "index.html",
        project / "compositions" / "chrome.html",
        project / "compositions" / "captions.html",
    ]
    for path in required:
        if not path.is_file():
            col.add("EP002", path, f"缺少 HyperFrames 多场景骨架必需文件: {path.name}")
    if not (project / "compositions" / "scene-01.html").is_file():
        col.add("EP002", project / "compositions", "至少需要 project/compositions/scene-01.html")
    forbidden = [
        project / "js" / "render.js",
        ep_root / "node_modules",
        project / "node_modules",
    ]
    for path in forbidden:
        if path.exists():
            col.add("EP002", path, f"存在被禁用的旧单体/依赖目录: {path.name}")


def _check_ep003(col: _Collector, html_files: list[pathlib.Path]) -> None:
    col.mark("EP003")
    for path in html_files:
        blocks = _inline_script_blocks(path.read_text(encoding="utf-8"))
        if not blocks:
            col.add("EP003", path, "缺少内联 <script> 块（需注册 paused 时间轴）")
            continue
        for idx, block in enumerate(blocks, start=1):
            code = _strip_js_comments(block)
            for m in _FROM_CALL_RE.finditer(code):
                receiver = m.group(1)
                if receiver in NON_GSAP_FROM_RECEIVERS:
                    continue
                col.add(
                    "EP003",
                    path,
                    f"第 {idx} 个 <script> 使用了被禁用的 {receiver}.from()（须一律用 fromTo()）",
                )
            if not _PAUSED_TIMELINE_RE.search(code):
                col.add(
                    "EP003",
                    path,
                    f"第 {idx} 个 <script> 缺少 gsap.timeline({{ paused: true }})",
                )
            if "window.__timelines[" not in code:
                col.add("EP003", path, f"第 {idx} 个 <script> 缺少 window.__timelines[...] 注册")


def _check_ep004(col: _Collector, html_files: list[pathlib.Path]) -> None:
    col.mark("EP004")
    for path in html_files:
        text = path.read_text(encoding="utf-8")
        clip_ids = _clip_ids(text)
        for block in _inline_script_blocks(text):
            for selector in _tween_selectors(_strip_js_comments(block)):
                if re.search(r"(?<![\w-])\.clip(?![\w-])", selector):
                    col.add("EP004", path, f"补间直接以 .clip 元素为目标: {selector!r}")
                    continue
                for cid in clip_ids:
                    if re.search(r"#" + re.escape(cid) + r"(?![\w-])", selector):
                        col.add("EP004", path, f"补间直接以 .clip 元素 #{cid} 为目标: {selector!r}")
                        break


def _declared_families(css: str) -> set[str]:
    families: set[str] = set()
    for block in _FONT_FACE_RE.findall(css):
        m = re.search(r"font-family\s*:\s*([^;]+)", block, re.I)
        if m:
            families.add(m.group(1).strip().strip("'\""))
    return families


def _check_ep005(col: _Collector, ep_root: pathlib.Path, html_files: list[pathlib.Path]) -> None:
    col.mark("EP005")
    project = ep_root / "project"
    tokens_path = project / "css" / "tokens.css"
    tokens_css = tokens_path.read_text(encoding="utf-8") if tokens_path.is_file() else ""

    targets: list[tuple[pathlib.Path, str]] = [
        (p, p.read_text(encoding="utf-8")) for p in sorted((project / "css").glob("*.css"))
    ]
    targets.extend((p, _css_text(p.read_text(encoding="utf-8"))) for p in html_files)

    for path, css in targets:
        css = _BLOCK_COMMENT_RE.sub("", css)
        declared = _declared_families(tokens_css) | _declared_families(css)

        for block in _FONT_FACE_RE.findall(css):
            for url in _URL_RE.findall(block):
                if any(host in url for host in EXTERNAL_FONT_HOSTS):
                    col.add("EP005", path, f"@font-face 引用了外部字体服务: {url}")
                elif re.match(r"https?://", url, re.I):
                    col.add("EP005", path, f"@font-face 的 src 使用了在线 URL: {url}")
                else:
                    name = url.replace("\\", "/").rsplit("/", 1)[-1]
                    if name not in ALLOWED_FONT_FILES:
                        col.add(
                            "EP005",
                            path,
                            f"@font-face 引用了未授权的字体文件 {name!r}"
                            f"（仅允许 {sorted(ALLOWED_FONT_FILES)}）",
                        )

        outside = _FONT_FACE_RE.sub("", css)
        for decl in re.findall(r"font-family\s*:\s*([^;}\n]+)", outside, re.I):
            for token in decl.split(","):
                name = token.strip().strip("'\"")
                if not name or name.startswith("var("):
                    continue
                if name.lower() in CSS_GENERIC_FAMILIES:
                    continue
                if name not in declared:
                    col.add(
                        "EP005",
                        path,
                        f"font-family 使用了未在 @font-face 声明的字体 {name!r}",
                    )


def _is_landscape(cfg: dict) -> bool:
    width, height = cfg.get("width"), cfg.get("height")
    if not isinstance(width, int) or not isinstance(height, int):
        return True
    return width >= height


def _check_ep006(col: _Collector, ep_root: pathlib.Path, cfg: dict) -> None:
    col.mark("EP006")
    project = ep_root / "project"
    chrome = project / "compositions" / "chrome.html"
    index = project / "index.html"
    captions = project / "compositions" / "captions.html"

    for path in (chrome, index):
        if not path.is_file():
            continue
        if DISCLAIMER_TEXT not in path.read_text(encoding="utf-8"):
            col.add("EP006", path, f"缺少常驻免责角标文案「{DISCLAIMER_TEXT}」")

    if chrome.is_file():
        chrome_text = chrome.read_text(encoding="utf-8")
        for prop, value in (
            ("top", "48px"),
            ("right", "72px"),
            ("top", "110px"),
            ("right", "48px"),
        ):
            if not re.search(rf"\b{prop}\s*:\s*{re.escape(value)}", chrome_text):
                col.add(
                    "EP006",
                    chrome,
                    f"chrome.html 缺少安全区规则 {prop}: {value}",
                )

    if captions.is_file():
        captions_text = captions.read_text(encoding="utf-8")
        if _is_landscape(cfg):
            if not re.search(r"bottom\s*:\s*84px", captions_text):
                col.add("EP006", captions, "横屏字幕安全区必须保持 bottom: 84px")
        else:
            if not re.search(r"bottom\s*:\s*360px", captions_text):
                col.add("EP006", captions, "竖屏字幕安全区必须保持 bottom: 360px")
            if not re.search(r"right\s*:\s*140px", captions_text):
                col.add("EP006", captions, "竖屏字幕安全区必须保持 right: 140px")


def _check_ep007(col: _Collector, ep_root: pathlib.Path) -> None:
    col.mark("EP007")
    project = ep_root / "project"
    model = project / "js" / "model.js"
    if not model.is_file():
        col.add("EP007", model, "缺少数据 SSOT project/js/model.js")
    else:
        text = model.read_text(encoding="utf-8")
        if not text.strip():
            col.add("EP007", model, "project/js/model.js 为空")
        node = shutil.which("node")
        if node:
            proc = subprocess.run(
                [node, "--check", str(model)], capture_output=True, text=True, encoding="utf-8"
            )
            if proc.returncode != 0:
                col.add(
                    "EP007",
                    model,
                    f"model.js 语法错误（node --check）: {(proc.stderr or '').strip()[:400]}",
                )
        for lineno, line in enumerate(text.splitlines(), start=1):
            if _LERP_RE.search(line) and "allow-lerp" not in line:
                col.add("EP007", model, f"第 {lineno} 行对静态数值调用了 lerp()（除非标注 allow-lerp）")

    for path in sorted((project / "compositions").glob("*.html")):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if _LERP_RE.search(line) and "allow-lerp" not in line:
                col.add("EP007", path, f"第 {lineno} 行调用了 lerp()（除非标注 allow-lerp）")


def _check_ep008(col: _Collector, ep_root: pathlib.Path, cfg: dict) -> None:
    col.mark("EP008")
    index = ep_root / "project" / "index.html"
    if not index.is_file():
        col.add("EP008", index, "缺少 project/index.html，无法校验分镜轨")
        return

    html = index.read_text(encoding="utf-8")
    scenes: list[dict] = []
    main_duration: float | None = None

    for _tag, attrs in _tag_attrs(html):
        comp_id = attrs.get("data-composition-id")
        if comp_id == "main":
            try:
                main_duration = float(attrs.get("data-duration", "nan"))
            except ValueError:
                main_duration = None
        src = attrs.get("data-composition-src")
        if src:
            if not (index.parent / src).is_file():
                col.add("EP008", index, f"data-composition-src 指向的文件不存在: {src}")
        if comp_id and _SCENE_ID_RE.match(comp_id):
            try:
                start = float(attrs.get("data-start", "nan"))
                duration = float(attrs.get("data-duration", "nan"))
            except ValueError:
                col.add("EP008", index, f"{comp_id} 的 data-start/data-duration 不是数值")
                continue
            scenes.append(
                {
                    "id": comp_id,
                    "element_id": attrs.get("id", ""),
                    "src": src or "",
                    "start": start,
                    "duration": duration,
                    "track": attrs.get("data-track-index", ""),
                }
            )

    if not scenes:
        col.add("EP008", index, "index.html 中没有任何 scene-XX 分镜轨")
        return

    scenes.sort(key=lambda s: s["start"])
    if scenes[0]["start"] > 0.05:
        col.add("EP008", index, f"首个分镜必须从 0 开始，当前 data-start={scenes[0]['start']}")

    for prev, curr in zip(scenes, scenes[1:]):
        gap = abs((prev["start"] + prev["duration"]) - curr["start"])
        if gap > 0.05:
            col.add(
                "EP008",
                index,
                f"分镜 {prev['id']} 结束于 {prev['start'] + prev['duration']:.3f}s，"
                f"与 {curr['id']} 起点 {curr['start']:.3f}s 不连续（差 {gap:.3f}s）",
            )

    last = scenes[-1]
    total_end = last["start"] + last["duration"]
    if main_duration is None:
        col.add("EP008", index, "main 合成缺少 data-duration，无法校验总时长")
    elif abs(total_end - main_duration) > 0.15:
        col.add(
            "EP008",
            index,
            f"分镜总时长 {total_end:.3f}s 与 main data-duration {main_duration:.3f}s 不一致",
        )

    scene_groups = cfg.get("sceneGroups")
    if isinstance(scene_groups, list) and scene_groups:
        if len(scene_groups) != len(scenes):
            col.add(
                "EP008",
                index,
                f"episode.json sceneGroups 有 {len(scene_groups)} 组，"
                f"但 index.html 有 {len(scenes)} 条 scene-XX 轨",
            )


def _check_ep009(col: _Collector, ep_root: pathlib.Path, html_files: list[pathlib.Path]) -> None:
    col.mark("EP009")
    for path in html_files:
        text = path.read_text(encoding="utf-8")
        for _quote, value in _SRC_ATTR_RE.findall(_strip_script_blocks(text)):
            _flag_forbidden_ref(col, path, value)
        for url in _URL_RE.findall(_strip_script_blocks(text)):
            _flag_forbidden_ref(col, path, url)

    comp_dir = ep_root / "project" / "compositions"
    for path in sorted(comp_dir.glob("scene-*.html")):
        text = path.read_text(encoding="utf-8")
        char_imgs = _CHAR_IMG_RE.findall(text)
        if len(char_imgs) < 2:
            continue
        targets = _char_handoff_targets(text)
        if not any(
            _has_fade_out_tween(_strip_js_comments(b), targets)
            for b in _inline_script_blocks(text)
        ):
            col.add(
                "EP009",
                path,
                f"同一分镜含 {len(char_imgs)} 个角色贴纸但缺少 opacity 退场交接，存在叠影风险",
            )


def _check_ep010(col: _Collector, ep_root: pathlib.Path, cfg: dict) -> None:
    """EP010：引用贴纸落盘/声明检查 + 模板占位符残留检查。"""
    col.mark("EP010")
    project = ep_root / "project"
    comp_dir = project / "compositions"

    stickers = cfg.get("stickers")
    declared = stickers if isinstance(stickers, dict) else {}

    # Check A：分镜引用的切分贴纸必须落盘，且母板 stem 必须在 stickers 中声明非空列表
    refs: dict[str, str] = {}
    for path in sorted(comp_dir.glob("scene-*.html")):
        for m in _SPLIT_STICKER_REF_RE.finditer(path.read_text(encoding="utf-8")):
            refs.setdefault(m.group(0), m.group(1))

    for rel in sorted(refs):
        stem = refs[rel]
        if not ((project / rel).is_file() or (ep_root / rel).is_file()):
            col.add("EP010", comp_dir, f"分镜引用的切分贴纸文件不存在: {rel}")
        names = declared.get(stem)
        if not isinstance(names, list) or not names:
            col.add(
                "EP010",
                comp_dir,
                f"分镜引用了贴纸板 {stem!r}（{rel}）但 episode.json stickers 未声明非空名称列表",
            )

    # Check B：已定制标题的剧集不得残留原始模板占位符
    title = cfg.get("title")
    title = title.strip() if isinstance(title, str) else ""
    if not title or title == TEMPLATE_PLACEHOLDER_TITLE:
        return

    targets: list[pathlib.Path] = [project / "index.html", project / "js" / "model.js"]
    targets.extend(sorted(comp_dir.glob("scene-*.html")))
    for path in targets:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for placeholder in FORBIDDEN_TEMPLATE_PLACEHOLDERS:
            if placeholder in text:
                col.add(
                    "EP010",
                    path,
                    f"已定制标题的剧集残留原始模板占位符: {placeholder!r}",
                )



def _flag_forbidden_ref(col: _Collector, path: pathlib.Path, value: str) -> None:
    """拦截三类不可移植的素材引用：本机绝对协议/绝对路径、上级目录穿越。"""
    norm = value.replace("\\", "/")
    if "file:///" in norm:
        col.add("EP009", path, f"引用了本机绝对协议路径: {value}")
    elif re.match(r"^[A-Za-z]:/", norm):
        col.add("EP009", path, f"引用了 Windows 绝对路径: {value}")
    elif norm.startswith("/Users/") or norm.startswith("/home/"):
        col.add("EP009", path, f"引用了本机绝对路径: {value}")
    elif any(seg == ".." for seg in norm.split("/")):
        col.add("EP009", path, f"引用了上级目录路径（禁止跨出剧集目录引用素材）: {value}")


# --------------------------------------------------------------------------- #
# 入口
# --------------------------------------------------------------------------- #


def lint_episode(ep_root: pathlib.Path) -> dict:
    """对单个剧集目录跑完 EP001-EP010，返回结构化体检结果。"""
    ep_root = pathlib.Path(ep_root)
    col = _Collector(ep_root)
    project = ep_root / "project"

    cfg = _check_ep001(col, ep_root)
    _check_ep002(col, ep_root)

    html_files: list[pathlib.Path] = []
    index = project / "index.html"
    if index.is_file():
        html_files.append(index)
    html_files.extend(sorted((project / "compositions").glob("*.html")))

    _check_ep003(col, html_files)
    _check_ep004(col, html_files)
    _check_ep005(col, ep_root, html_files)
    _check_ep006(col, ep_root, cfg)
    _check_ep007(col, ep_root)
    _check_ep008(col, ep_root, cfg)
    _check_ep009(col, ep_root, html_files)
    _check_ep010(col, ep_root, cfg)

    errors = col.errors()
    warnings = col.warnings()
    checks = []
    for rule_id, title in RULE_TITLES.items():
        rule_errors = [i for i in errors if i.rule_id == rule_id]
        rule_warnings = [i for i in warnings if i.rule_id == rule_id]
        checks.append(
            {
                "rule_id": rule_id,
                "title": title,
                "checked": rule_id in col.checked,
                "passed": not rule_errors,
                "error_count": len(rule_errors),
                "warning_count": len(rule_warnings),
            }
        )

    return {
        "episode": str(ep_root),
        "passed": len(errors) == 0,
        "errors": [asdict(i) for i in errors],
        "warnings": [asdict(i) for i in warnings],
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="HyperFrames 剧集契约机械体检（EP001-EP010）")
    parser.add_argument("--episode-dir", default=None, help="剧集根目录（默认按 SSOT 规则解析）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args(argv)

    ep_root = resolve_episode_root(args.episode_dir, fallback_file=__file__)
    result = lint_episode(ep_root)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"剧集: {result['episode']}")
        for check in result["checks"]:
            mark = "OK  " if check["passed"] else "FAIL"
            print(f"  [{mark}] {check['rule_id']} {check['title']}")
        for issue in result["errors"]:
            print(f"  ERROR {issue['rule_id']} {issue['file']}: {issue['message']}")
        for issue in result["warnings"]:
            print(f"  WARN  {issue['rule_id']} {issue['file']}: {issue['message']}")
        print("结论:", "PASSED" if result["passed"] else "FAILED")

    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
