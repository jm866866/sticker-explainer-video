#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从真实旁白音频生成逐句时间轴。

做法：用 ffmpeg silencedetect 找出全部静音段，再按「句间停顿数 = 句数-1、
句内停顿数 = 逗号数、外加开头一段」的结构，把静音段一一对应到真实语句边界。
若检测到的静音段数量与文案结构不符，直接报错退出，不做猜测性分配。

输出：
  project/js/timeline-data.js   （供逐帧渲染页读取，避免 file:// 下的 fetch 限制）
  out/timeline.json             （供审计与字幕生成）
"""
import html
import json
import pathlib
import re
import subprocess
import sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

from episode_config import load_episode, resolve_episode_root, resolve_path

ROOT = resolve_episode_root(fallback_file=__file__)

DEFAULT_BGM_REL = "assets/audio/bgm/bgm_main.wav"


def srt_time(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt(rows: list[dict]) -> str:
    blocks = []
    for i, s in enumerate(rows, start=1):
        text = "\n".join(s["lines"])
        blocks.append(f"{i}\n{srt_time(s['start'])} --> {srt_time(s['end'])}\n{text}\n")
    return "\n".join(blocks)


def _fmt_sec(val: float) -> str:
    return f"{max(0.0, float(val)):.3f}".rstrip("0").rstrip(".") or "0"


def sync_hyperframes_captions(payload: dict) -> None:
    """按 timeline.json 自动生成 HyperFrames 声明式字幕子组合 project/compositions/captions.html。"""
    cap_path = ROOT / "project" / "compositions" / "captions.html"
    if not cap_path.parent.is_dir():
        return

    tpl = payload.get("template", "sticker")
    w = int(payload.get("width", 1920))
    h = int(payload.get("height", 1080))
    is_landscape = w >= h
    theme = payload.get("theme") or {}
    rows = payload.get("sentences") or []

    clips_html: list[str] = []
    tween_lines: list[str] = []
    for idx, row in enumerate(rows, start=1):
        start = float(row["start"])
        end = float(row["end"])
        dur = max(0.05, end - start)
        cid = f"cap-{idx:02d}"
        lines = row.get("lines") or [row.get("text", "")]
        max_len = max((len(ln) for ln in lines), default=0)
        cls_extra = " cap-two-line" if len(lines) > 1 else ""
        if len(lines) == 1 and max_len > 22:
            cls_extra += " cap-compact"
        inner_html = "<br/>".join(html.escape(ln) for ln in lines)
        clips_html.append(
            f'    <div id="{cid}" class="clip cap-slot" data-start="{_fmt_sec(start)}" '
            f'data-duration="{_fmt_sec(dur)}" data-track-index="0" data-layout-allow-caption-zone>\n'
            f'      <div id="{cid}-box" class="cap-box{cls_extra}">{inner_html}</div>\n'
            f'    </div>'
        )
        if idx == 1:
            tween_lines.append(
                f'      tl.fromTo("#{cid}-box", {{ opacity: 0.92, y: 4 }}, {{ opacity: 1, y: 0, duration: 0.12, ease: "power2.out" }}, {_fmt_sec(start)});'
            )
        else:
            tween_lines.append(
                f'      tl.fromTo("#{cid}-box", {{ opacity: 0, y: 10 }}, {{ opacity: 1, y: 0, duration: 0.14, ease: "power2.out" }}, {_fmt_sec(start)});'
            )

    fg_color = theme.get("cream", "#f7f1e3")
    font_face = (
        "@font-face {\n"
        "      font-family: 'HFNotoSansSC';\n"
        "      src: url('assets/fonts/NotoSansSC-Bold.otf') format('opentype');\n"
        "      font-weight: 700 900;\n"
        "      font-style: normal;\n"
        "    }"
    )
    box_style = (
        f"      font-family: 'HFNotoSansSC', sans-serif;\n"
        f"      background: rgba(41, 67, 47, 0.94);\n"
        f"      color: {fg_color};\n"
        f"      border-radius: {22 if is_landscape else 26}px;\n"
        f"      box-shadow: 0 10px 28px rgba(31, 43, 34, 0.18);\n"
    )

    if is_landscape:
        slot_pos = "      left: 160px;\n      right: 160px;\n      bottom: 84px;\n"
        fs_main, fs_compact, fs_two, pad_main = 42, 38, 34, "18px 36px"
    else:
        slot_pos = "      left: 70px;\n      right: 140px;\n      bottom: 360px;\n"
        fs_main, fs_compact, fs_two, pad_main = 44, 40, 38, "24px 30px"

    cap_doc = f"""<!-- 由 tools/build_timeline.py 自动生成，请勿手改；如需调断行请改 episode.json 的 subtitleLines -->
<template>
  <style>
    {font_face}
    #root {{
      position: absolute;
      inset: 0;
      pointer-events: none;
    }}
    .cap-slot {{
      position: absolute;
{slot_pos}      display: flex;
      justify-content: center;
      align-items: flex-end;
    }}
    .cap-box {{
      width: 100%;
      padding: {pad_main};
      text-align: center;
      font-size: {fs_main}px;
      font-weight: 700;
      line-height: 1.34;
      letter-spacing: 0.5px;
{box_style}    }}
    .cap-box.cap-compact {{
      font-size: {fs_compact}px;
    }}
    .cap-box.cap-two-line {{
      font-size: {fs_two}px;
    }}
  </style>
  <div id="root" data-composition-id="captions" data-width="{w}" data-height="{h}">
{chr(10).join(clips_html)}
  </div>
  <script>
    (function () {{
      window.__timelines = window.__timelines || {{}};
      const tl = gsap.timeline({{ paused: true }});
{chr(10).join(tween_lines)}
      window.__timelines["captions"] = tl;
    }})();
  </script>
</template>
"""
    cap_path.write_text(cap_doc, encoding="utf-8")


def sync_hyperframes_chrome(payload: dict) -> None:
    """同步 project/compositions/chrome.html 的宽高、方向类、标题与进度点数据。"""
    chrome_path = ROOT / "project" / "compositions" / "chrome.html"
    if not chrome_path.is_file():
        return
    text = chrome_path.read_text(encoding="utf-8")
    w = int(payload.get("width", 1920))
    h = int(payload.get("height", 1080))
    is_portrait = h > w
    dur = float(payload.get("duration", 9.0))
    top_label = payload.get("topLabel") or "知识小实验"
    groups = payload.get("sceneGroups") or []
    rows = payload.get("sentences") or []
    total_scenes = len(groups) if groups else max(1, len(rows))

    text = re.sub(r'data-width="\d+"', f'data-width="{w}"', text)
    text = re.sub(r'data-height="\d+"', f'data-height="{h}"', text)
    if is_portrait:
        text = re.sub(r'id="root"\s+class="([^"]*?)"', lambda m: f'id="root" class="{m.group(1)} is-portrait"' if "is-portrait" not in m.group(1) else m.group(0), text, count=1)
    else:
        text = re.sub(r'\s+is-portrait\b', "", text)
    text = re.sub(
        r'(<span id="chrome-label"[^>]*>)([^<]*)(</span>)',
        lambda m: f"{m.group(1)}{html.escape(top_label)}{m.group(3)}",
        text,
    )
    text = re.sub(r'const TOTAL_SCENES = \d+;', f'const TOTAL_SCENES = {total_scenes};', text)
    text = re.sub(r'const TOTAL_DURATION = [0-9.]+;', f'const TOTAL_DURATION = {_fmt_sec(dur)};', text)
    chrome_path.write_text(text, encoding="utf-8")


def sync_hyperframes_index(payload: dict) -> None:
    """同步 HyperFrames 根文件 project/index.html 的画幅、时长、字幕轨与音轨。"""
    idx_path = ROOT / "project" / "index.html"
    if not idx_path.is_file():
        return
    text = idx_path.read_text(encoding="utf-8")
    if 'data-composition-id="main"' not in text:
        return

    w = int(payload.get("width", 1920))
    h = int(payload.get("height", 1080))
    fps = int(payload.get("fps", 30))
    dur = float(payload.get("duration", 9.0))
    dur_str = _fmt_sec(dur)
    audio_rel = str(payload.get("audio") or "assets/audio/narration.mp3").replace("\\", "/")
    title = str(payload.get("title") or "短视频工程")

    text = re.sub(r'<title>[^<]*</title>', f'<title>{html.escape(title)}</title>', text, count=1)
    text = re.sub(r'content="width=\d+,\s*height=\d+"', f'content="width={w}, height={h}"', text)
    text = re.sub(r'--stage-w:\s*\d+px;', f'--stage-w: {w}px;', text)
    text = re.sub(r'--stage-h:\s*\d+px;', f'--stage-h: {h}px;', text)
    text = re.sub(r'data-width="\d+"', f'data-width="{w}"', text)
    text = re.sub(r'data-height="\d+"', f'data-height="{h}"', text)
    text = re.sub(r'data-fps="\d+"', f'data-fps="{fps}"', text)

    # 更新 main / chrome / captions / narration 的 data-duration
    for cid in ("main", "chrome", "captions"):
        text = re.sub(
            rf'(data-composition-id="{cid}"[^>]*?data-duration=")[0-9.]+(")',
            rf"\g<1>{dur_str}\g<2>",
            text,
            flags=re.S,
        )

    # 若工程仍处于单场景占位阶段（仅存在 scene-01），自动将 scene-01 时长对齐整片时长
    scene_hosts = re.findall(r'data-composition-id="(scene-\d+)"', text)
    if scene_hosts == ["scene-01"]:
        text = re.sub(
            r'(data-composition-id="scene-01"[^>]*?data-duration=")[0-9.]+(")',
            rf"\g<1>{dur_str}\g<2>",
            text,
            flags=re.S,
        )
        scene01_path = ROOT / "project" / "compositions" / "scene-01.html"
        if scene01_path.is_file():
            s_text = scene01_path.read_text(encoding="utf-8")
            s_text = re.sub(r'data-width="\d+"', f'data-width="{w}"', s_text)
            s_text = re.sub(r'data-height="\d+"', f'data-height="{h}"', s_text)
            if h > w:
                s_text = re.sub(
                    r'id="root"\s+class="([^"]*?)"',
                    lambda m: f'id="root" class="{m.group(1)} is-portrait"' if "is-portrait" not in m.group(1) else m.group(0),
                    s_text,
                    count=1,
                )
            else:
                s_text = re.sub(r'\s+is-portrait\b', "", s_text)
            s_text = re.sub(
                r'(class="clip scene-stage"[^>]*?data-duration=")[0-9.]+(")',
                rf"\g<1>{dur_str}\g<2>",
                s_text,
                flags=re.S,
            )
            scene01_path.write_text(s_text, encoding="utf-8")

    # 同步或插入真实旁白 <audio id="narration"> 与预校准主 BGM <audio id="bgm-main">
    audio_file = resolve_path(audio_rel, root=ROOT)
    audio_tag = (
        f'      <audio id="narration" class="clip" src="{audio_rel}" '
        f'data-start="0" data-duration="{dur_str}" data-track-index="3" data-volume="1"></audio>'
    )
    bgm_rel = payload.get("bgm") or DEFAULT_BGM_REL
    bgm_file = resolve_path(bgm_rel, root=ROOT)
    bgm_tags: list[str] = []
    if bgm_file.is_file() and dur > 0:
        try:
            bgm_src_dur = max(1.0, probe_duration(bgm_file))
        except Exception:
            bgm_src_dur = 110.81
        cursor = 0.0
        seg_idx = 1
        while cursor < dur - 1e-3:
            seg_dur = min(bgm_src_dur, dur - cursor)
            seg_id = "bgm-main" if seg_idx == 1 else f"bgm-main-{seg_idx}"
            fade_in = ' data-fade-in="0.4"' if seg_idx == 1 else ""
            fade_out = ' data-fade-out="1.6"' if cursor + seg_dur >= dur - 1e-3 else ""
            bgm_tags.append(
                f'      <audio id="{seg_id}" class="clip" src="{bgm_rel}" '
                f'data-start="{_fmt_sec(cursor)}" data-duration="{_fmt_sec(seg_dur)}" '
                f'data-track-index="4" data-volume="1.0"{fade_in}{fade_out}></audio>'
            )
            cursor += seg_dur
            seg_idx += 1

    bgm_block = "\n".join(bgm_tags)
    combined_audio = audio_tag + (f"\n{bgm_block}" if bgm_block else "")

    if re.search(r'<audio\s+id="narration"[^>]*></audio>', text):
        text = re.sub(r'<audio\s+id="narration"[^>]*></audio>', audio_tag.strip(), text)
        if bgm_block:
            # 清理既有 bgm-main* 后紧跟 narration 重新写入，保持幂等
            text = re.sub(r'\n\s*<audio\s+id="bgm-main(?:-\d+)?"[^>]*></audio>', "", text)
            text = re.sub(
                r'(<audio\s+id="narration"[^>]*></audio>)',
                lambda m: f"{m.group(1)}\n{bgm_block}",
                text,
                count=1,
            )
    elif audio_file.is_file() and "<!-- AUDIO_SLOT -->" in text:
        text = text.replace("<!-- AUDIO_SLOT -->", combined_audio)

    idx_path.write_text(text, encoding="utf-8")


def read_script(script_path: pathlib.Path) -> str:
    raw = script_path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise SystemExit("文案编码无法识别")


def probe_duration(audio_path: pathlib.Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(audio_path)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def detect_silences(audio_path: pathlib.Path, silence_db: float, silence_d: float):
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(audio_path),
         "-af", f"silencedetect=noise={silence_db}dB:d={silence_d}",
         "-f", "null", "-"],
        capture_output=True, text=True,
    )
    log = proc.stderr
    starts = [float(m) for m in re.findall(r"silence_start:\s*([0-9.]+)", log)]
    ends = [float(m) for m in re.findall(r"silence_end:\s*([0-9.]+)", log)]
    if len(starts) != len(ends):
        raise SystemExit(f"静音段起止数量不一致: {len(starts)} vs {len(ends)}")
    return [{"start": s, "end": e} for s, e in zip(starts, ends)]


def count_commas(text: str) -> int:
    return len(re.findall(r"[，,、]", text))


def wrap_lines(text: str, max_chars: int) -> list[str]:
    """Fallback subtitle line wrapper when episode.json has no explicit entry."""
    if len(text) <= max_chars:
        return [text]
    parts = re.split(r"(?<=[，,、；;])", text)
    parts = [p for p in parts if p]
    if len(parts) > 1:
        lines, cur = [], ""
        for p in parts:
            if cur and len(cur) + len(p) > max_chars:
                lines.append(cur)
                cur = p
            else:
                cur += p
        if cur:
            lines.append(cur)
        if all(len(ln) <= max_chars for ln in lines):
            return lines
    mid = (len(text) + 1) // 2
    return [text[:mid], text[mid:]]


def parse_srt_time(ts: str) -> float:
    """Parse HH:MM:SS,mmm (or .mmm) into seconds."""
    m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)", ts.strip())
    if not m:
        raise SystemExit(f"无法解析 SRT 时间戳: {ts}")
    h, mi, s, ms = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    return h * 3600 + mi * 60 + s + ms / 1000.0


def build_from_srt(srt_path: pathlib.Path, duration: float, max_chars: int,
                   subtitle_map: dict, replacements: dict) -> list[dict]:
    """Parse an existing SRT file into timeline sentence rows."""
    raw = srt_path.read_text(encoding="utf-8-sig").strip()
    blocks = re.split(r"\r?\n\s*\r?\n", raw)
    rows = []
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 3 or "-->" not in lines[1]:
            continue
        idx = int(lines[0])
        t_start, t_end = [parse_srt_time(part) for part in lines[1].split("-->")]
        text = "".join(lines[2:])
        for src, dst in replacements.items():
            text = text.replace(src, dst)
        if t_end <= t_start:
            raise SystemExit(f"SRT 第 {idx} 条起止时间异常: {t_start} >= {t_end}")
        if t_end > duration + 0.25:
            raise SystemExit(f"SRT 第 {idx} 条结束时间 {t_end}s 超出音频总长 {duration}s")
        chars = len(re.sub(r"[，,、。？！]", "", text))
        wrapped = subtitle_map.get(str(idx)) or wrap_lines(text, max_chars)
        rows.append({
            "index": idx,
            "text": text,
            "lines": wrapped,
            "start": round(t_start, 3),
            "end": round(min(t_end, duration), 3),
            "duration": round(min(t_end, duration) - t_start, 3),
            "pauses": [],
            "chars": chars,
            "charsPerSecond": round(chars / max(0.1, min(t_end, duration) - t_start), 2),
        })
    return rows


def main() -> int:
    cfg = load_episode()
    audio_rel = cfg.get("audio", "assets/audio/narration.mp3")
    script_rel = cfg.get("script", "assets/narration.txt")
    srt_rel = cfg.get("srt")
    audio_path = resolve_path(audio_rel)
    fps = int(cfg.get("fps", 30))
    silence_db = float(cfg.get("silenceDb", -32))
    silence_d = float(cfg.get("silenceMinDuration", 0.18))
    max_chars = int(cfg.get("subtitleMaxCharsPerLine", 26))
    subtitle_map = cfg.get("subtitleLines", {})
    replacements = cfg.get("textReplacements", {})

    duration = probe_duration(audio_path)
    silences = []
    if srt_rel and resolve_path(srt_rel).exists():
        rows = build_from_srt(resolve_path(srt_rel), duration, max_chars, subtitle_map, replacements)
    else:
        script_path = resolve_path(script_rel)
        sentences = [ln.strip() for ln in read_script(script_path).splitlines() if ln.strip()]
        silences = detect_silences(audio_path, silence_db, silence_d)

        commas = [count_commas(s) for s in sentences]
        expected = 1 + sum(commas) + (len(sentences) - 1)
        if len(silences) != expected:
            preview = "\n".join(
                f"  #{i + 1}: {s['start']:.3f}s - {s['end']:.3f}s (dur {s['end'] - s['start']:.3f}s)"
                for i, s in enumerate(silences)
            )
            raise SystemExit(
                f"静音段数量与文案结构不符：检测到 {len(silences)} 段，"
                f"按「开头1 + 逗号{sum(commas)} + 句间{len(sentences)-1} = {expected}」应为 {expected} 段。\n"
                f"请在 episode.json 中调整 silenceDb / silenceMinDuration 后重跑，禁止猜测分配。\n"
                f"已检测静音段：\n{preview}"
            )

        cursor = 0
        start_at = silences[cursor]["end"]
        cursor += 1
        rows = []
        for i, text in enumerate(sentences):
            start = start_at
            pauses = []
            for _ in range(commas[i]):
                pauses.append({"start": silences[cursor]["start"], "end": silences[cursor]["end"]})
                cursor += 1
            if i == len(sentences) - 1:
                end = duration
            else:
                join = silences[cursor]
                end = join["start"]
                start_at = join["end"]
                cursor += 1
            chars = len(re.sub(r"[，,、。？！]", "", text))
            lines = subtitle_map.get(str(i + 1)) or wrap_lines(text, max_chars)
            rows.append({
                "index": i + 1,
                "text": text,
                "lines": lines,
                "start": round(start, 3),
                "end": round(end, 3),
                "duration": round(end - start, 3),
                "pauses": [{"start": round(p["start"], 3), "end": round(p["end"], 3)} for p in pauses],
                "chars": chars,
                "charsPerSecond": round(chars / (end - start), 2),
            })

    payload = {
        "template": cfg.get("template", "sticker"),
        "title": cfg.get("title", "彩色贴纸风知识短视频"),
        "topLabel": cfg.get("topLabel", "知识小实验"),
        "width": int(cfg.get("width", 1920)),
        "height": int(cfg.get("height", 1080)),
        "theme": cfg.get("theme", {}),
        "audio": audio_rel,
        "bgm": cfg.get("bgm", DEFAULT_BGM_REL),
        "duration": round(duration, 3),
        "fps": fps,
        "silenceDb": silence_db,
        "silenceMinDuration": silence_d,
        "silenceSegments": len(silences),
        "sceneGroups": cfg.get("sceneGroups", []),
        "sentences": rows,
    }

    js_path = ROOT / "project" / "js" / "timeline-data.js"
    js_path.parent.mkdir(parents=True, exist_ok=True)
    js_path.write_text(
        "// 由 tools/build_timeline.py 从真实旁白生成，请勿手改。\n"
        "window.TIMELINE = " + json.dumps(payload, ensure_ascii=False, indent=2) + ";\n",
        encoding="utf-8",
    )
    out_json = ROOT / "out" / "timeline.json"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    out_srt = ROOT / "out" / "captions.srt"
    out_srt.write_text(build_srt(rows), encoding="utf-8")

    # 若当前工程为 HyperFrames 原生架构，自动同步根组合、常驻条与声明式字幕轨
    sync_hyperframes_captions(payload)
    sync_hyperframes_chrome(payload)
    sync_hyperframes_index(payload)

    print(f"音频总长 {duration:.3f}s   静音段 {len(silences)}   句数 {len(rows)}")
    print(f"{'#':>2} {'起':>7} {'止':>7} {'时长':>6} {'字/秒':>6}  停顿  字幕")
    for r in rows:
        ps = " ".join(f"{p['start']:.2f}-{p['end']:.2f}" for p in r["pauses"]) or "-"
        print(f"{r['index']:>2} {r['start']:>7.3f} {r['end']:>7.3f} "
              f"{r['duration']:>6.2f} {r['charsPerSecond']:>6.2f}  {ps:<24} {r['text'][:16]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
