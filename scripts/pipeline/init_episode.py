#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 raw/<slug>/ 一键初始化新剧集到 output/<slug>/。

唯一模板：
  - sticker    : 知识科普 · 彩色贴纸风（支持任意主题）

配音策略（音频优先，零强制外部依赖）：
  1. raw/<slug>/ 中已有音频（.mp3 / .wav / .m4a）时直接使用，不需要任何 TTS 技能；
  2. 需要合成时调用可选外部配音技能（VOICE_CLONE_TTS_SKILL_DIR，默认
     ~/.agents/skills/voice-clone-tts），音色由 --speaker / DEFAULT_TTS_SPEAKER 指定；
  3. --skip-tts 只初始化工程骨架（可无音频文件），跳过时间轴生成。

用法：
  python scripts/pipeline/init_episode.py --slug 2026-11-17-example
  python scripts/pipeline/init_episode.py --slug 2026-11-17-example --title "示例选题" --skip-tts
  python scripts/pipeline/init_episode.py --slug 2026-11-17-topic --template sticker --orientation portrait --shared char_demo,props
"""
import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

PIPELINE_DIR = pathlib.Path(__file__).resolve().parent
LIB_DIR = PIPELINE_DIR.parent / "lib"
for _p in (PIPELINE_DIR, LIB_DIR):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from _env_loader import load_repo_env  # noqa: E402

load_repo_env()

_VOICE_CLONE_SCRIPTS = (
    pathlib.Path(
        os.environ.get("VOICE_CLONE_TTS_SKILL_DIR")
        or str(pathlib.Path.home() / ".agents" / "skills" / "voice-clone-tts")
    ).expanduser()
    / "scripts"
)
if _VOICE_CLONE_SCRIPTS.is_dir() and str(_VOICE_CLONE_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_VOICE_CLONE_SCRIPTS))

try:
    from narration_pipeline import (  # noqa: E402
        DEFAULT_NARRATION_GAP_SEC,
        DEFAULT_NARRATION_SPEED,
        resolve_or_synthesize_narration,
    )
except ImportError:
    # 可选外部配音技能未安装：音频优先 / --skip-tts 场景完全不需要它。
    DEFAULT_NARRATION_GAP_SEC = 0.12
    DEFAULT_NARRATION_SPEED = 1.15
    resolve_or_synthesize_narration = None  # type: ignore[assignment]

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
RAW_DIR = ROOT / "raw"
TEMPLATE_ROOT = ROOT / "scripts" / "templates"
ASSETS_ROOT = ROOT / "assets"
SCRIPTS_TOOLS = ROOT / "scripts" / "tools"
OUTPUT_ROOT = ROOT / "output"

TEMPLATES = ("sticker",)
OPTIONAL_NPC_SHEET = "char_npc"
ORIENTATIONS = {
    "landscape": (1920, 1080),
    "portrait": (1080, 1920),
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

AUDIO_SOURCE_EXISTING = "existing-audio"
AUDIO_SOURCE_MANUAL = "manual"
AUDIO_SOURCE_EXTERNAL = "external-tts"
AUDIO_SOURCE_SKIPPED = "skipped"

DEFAULT_BGM_REL = "assets/audio/bgm/bgm_main.wav"


def resolve_speaker(value: str | None) -> str:
    """解析配音音色名：显式参数 > 环境变量 DEFAULT_TTS_SPEAKER > default。"""
    if value and value.strip():
        return value.strip()
    env_value = os.environ.get("DEFAULT_TTS_SPEAKER", "").strip()
    return env_value or "default"


def read_text_auto(path: pathlib.Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def extract_srt_text(srt_path: pathlib.Path) -> str:
    raw = read_text_auto(srt_path)
    lines = []
    for ln in raw.splitlines():
        s = ln.strip()
        if not s or s.isdigit() or "-->" in s:
            continue
        lines.append(s)
    return "\n".join(lines)


def detect_template(text: str, title: str = "", slug: str = "") -> tuple[str, dict]:
    """统一返回唯一模板 sticker（不做关键词打分）。"""
    del text, title, slug
    info = {
        "mode": "fixed_single_template",
        "paper_score": 0,
        "sticker_score": 0,
        "paper_hits": [],
        "sticker_hits": [],
    }
    return "sticker", info


def find_media(folder: pathlib.Path):
    audio = None
    srt = None
    txt = None
    images: list[pathlib.Path] = []
    exclude_prefixes = ("audio_mix", "temp", "trimmed")
    for p in sorted(folder.iterdir()):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        stem = p.stem.lower()
        if ext in (".mp3", ".wav", ".m4a") and not stem.startswith(exclude_prefixes):
            if audio is None or stem in ("audio", "narration", "音频"):
                audio = p
        elif ext == ".srt" and srt is None:
            srt = p
        elif ext == ".txt":
            if txt is None or (p.name in ("narration.txt", "文案.txt") and txt.name not in ("narration.txt", "文案.txt")):
                txt = p
        elif ext in IMAGE_EXTS:
            images.append(p)
    # 兼容导出工具自带一层子目录（如 raw/<slug>/exported/*.mp3）
    for p in sorted(folder.rglob("*")):
        if not p.is_file() or p.parent == folder:
            continue
        if p.parent.name == "clippings":
            if p.suffix.lower() in IMAGE_EXTS:
                images.append(p)
            continue
        ext = p.suffix.lower()
        stem = p.stem.lower()
        if ext in (".mp3", ".wav", ".m4a") and not stem.startswith(exclude_prefixes) and audio is None:
            audio = p
        elif ext == ".srt" and srt is None:
            srt = p
    return audio, srt, txt, images


def link_or_sync_dir(src: pathlib.Path, dst: pathlib.Path) -> None:
    """将工作区或剧集资产目录挂入 project/assets/（Windows 优先目录 Junction，失败回退复制）。"""
    if not src.exists():
        dst.mkdir(parents=True, exist_ok=True)
        return
    if dst.exists():
        if sys.platform == "win32" and getattr(os.lstat(dst), "st_reparse_tag", 0):
            subprocess.run(["cmd", "/c", "rmdir", str(dst)], capture_output=True)
        else:
            shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(dst), str(src)],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            return
    shutil.copytree(src, dst)


def collect_copy_text(srt: pathlib.Path | None, txt: pathlib.Path | None) -> str:
    parts = []
    if txt is not None and txt.exists():
        parts.append(read_text_auto(txt))
    if srt is not None and srt.exists():
        parts.append(extract_srt_text(srt))
    return "\n".join(parts)


def _missing_audio_message(slug: str) -> str:
    return (
        f"未检测到 raw/{slug}/ 下的音频文件，且未配置外部 TTS 技能（voice-clone-tts）。\n"
        "请三选一：\n"
        f"  1) 将 audio.mp3 / audio.wav / audio.m4a 放入 raw/{slug}/ 后重跑；\n"
        "  2) 传入 --skip-tts 仅初始化工程骨架（无需音频文件）；\n"
        "  3) 设置环境变量 VOICE_CLONE_TTS_SKILL_DIR 指向配音技能根目录。"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="从 raw/ 初始化一集新短视频工程（唯一模板 sticker 彩色贴纸风）")
    ap.add_argument("--slug", required=True, help="raw/ 下的子目录名（如 2026-11-17-topic）")
    ap.add_argument(
        "--template",
        choices=("auto", *TEMPLATES),
        default="sticker",
        help="模板风格：sticker（唯一模板，彩色贴纸风；auto 兼容保留并固定路由至 sticker）",
    )
    ap.add_argument(
        "--orientation",
        choices=tuple(ORIENTATIONS.keys()),
        default="landscape",
        help="画幅方向：landscape（默认，1920×1080 横屏）| portrait（1080×1920 竖屏）",
    )
    ap.add_argument("--title", default=None, help="剧集标题")
    ap.add_argument("--top-label", default=None, help="画面左上角栏目眉（默认按模板自动设置）")
    ap.add_argument("--shared", default="", help="需复用的 assets/stickers/sheets 名称（逗号分隔）")
    ap.add_argument(
        "--audio-source",
        choices=("auto", "external-tts", "manual"),
        default="auto",
        help=(
            "配音来源：auto=raw/ 已有音频则直接使用，否则调用外部配音技能；"
            "external-tts=强制调用外部配音技能重新合成；"
            "manual=强制要求 raw/<slug>/ 中已有手录音频"
        ),
    )
    ap.add_argument(
        "--speaker",
        default=None,
        help="外部配音技能的 speaker 名（默认读取环境变量 DEFAULT_TTS_SPEAKER，否则 default）",
    )
    ap.add_argument(
        "--skip-tts",
        action="store_true",
        help="跳过配音合成，仅初始化工程骨架（可无音频文件；不生成时间轴）",
    )
    ap.add_argument(
        "--tts-speed",
        type=float,
        default=DEFAULT_NARRATION_SPEED,
        help=f"外部配音语速倍率（默认 {DEFAULT_NARRATION_SPEED}）",
    )
    ap.add_argument(
        "--tts-gap",
        type=float,
        default=DEFAULT_NARRATION_GAP_SEC,
        help=f"外部配音句间静音秒数（默认 {DEFAULT_NARRATION_GAP_SEC}）",
    )
    ap.add_argument(
        "--no-trim-silence",
        action="store_true",
        help="关闭单句首尾死静音轻量裁剪（默认开启）",
    )
    ap.add_argument("--keep-alive", action="store_true", help="外部配音合成后保留远端会话不自动关机")
    ap.add_argument(
        "--tools-mode",
        choices=("link", "copy"),
        default="link",
        help="剧集 tools/ 挂载方式：link（默认，Windows 目录 Junction 指向 scripts/tools 单一真身，零冗余零漂移）| copy（物化完整拷贝，供脱离本仓打包）",
    )
    ap.add_argument("--force", action="store_true", help="若目标剧集目录已存在则覆盖重置")
    args = ap.parse_args()

    speaker = resolve_speaker(args.speaker)

    src_dir = RAW_DIR / args.slug
    if not src_dir.exists():
        raise SystemExit(f"找不到投递目录: {src_dir}")

    audio, srt, txt, images = find_media(src_dir)
    if srt is None and txt is None:
        raise SystemExit(f"{src_dir} 中缺少字幕或文案文件（.srt / .txt）")
    if args.audio_source == "manual" and audio is None:
        raise SystemExit(
            f"{src_dir} 中缺少手录音频文件（--audio-source manual 要求提供 .mp3 / .wav / .m4a）"
        )

    staged_tts_tmp: tempfile.TemporaryDirectory | None = None
    resolved_audio_source = AUDIO_SOURCE_SKIPPED
    audio_dest: pathlib.Path | None = None
    try:
        if audio is not None and args.audio_source != "external-tts":
            # 音频优先：raw/ 已有音频，直接用，不依赖任何 TTS 技能
            resolved_audio_source = (
                AUDIO_SOURCE_MANUAL if args.audio_source == "manual" else AUDIO_SOURCE_EXISTING
            )
        elif args.skip_tts:
            if audio is not None:
                resolved_audio_source = AUDIO_SOURCE_EXISTING
            else:
                resolved_audio_source = AUDIO_SOURCE_SKIPPED
                print("[skip-tts] 未提供旁白音频：仅初始化工程骨架，跳过时间轴生成。")
        else:
            if resolve_or_synthesize_narration is None:
                raise RuntimeError(_missing_audio_message(args.slug))
            resolved_audio_source = AUDIO_SOURCE_EXTERNAL
            staged_tts_tmp = tempfile.TemporaryDirectory(prefix="sticker_tts_")
            tmp_dir = pathlib.Path(staged_tts_tmp.name)
            tts_text_src = txt
            if tts_text_src is None and srt is not None:
                tts_text_src = tmp_dir / "extracted_from_srt.txt"
                tts_text_src.write_text(extract_srt_text(srt), encoding="utf-8")
            tts_res = resolve_or_synthesize_narration(
                text_path=tts_text_src,
                out_audio=tmp_dir / "narration.mp3",
                out_srt=tmp_dir / "narration.srt",
                raw_dir=src_dir,
                audio_source="colab" if args.audio_source == "external-tts" else "auto",
                speaker=speaker,
                speed=args.tts_speed,
                gap_sec=args.tts_gap,
                trim_silence=not args.no_trim_silence,
                keep_alive=args.keep_alive,
                loudnorm=True,
            )
            audio = pathlib.Path(tts_res["audio"])
            if tts_res.get("srt"):
                srt = pathlib.Path(tts_res["srt"])

        if args.template == "auto":
            selected_template = "sticker"
            print("[auto] 已固定为唯一模板: sticker")
        else:
            selected_template = args.template
            print(f"[manual] 指定风格: {selected_template}")

        template_dir = TEMPLATE_ROOT / selected_template
        if not template_dir.exists():
            raise SystemExit(f"找不到模板目录: {template_dir}")

        ep_dir = OUTPUT_ROOT / args.slug
        if ep_dir.exists():
            if not args.force:
                raise SystemExit(f"目标目录已存在: {ep_dir}（如需重置请加 --force）")
            # 先安全卸载剧集内可能存在的目录 Junction，绝不伤及真身目录
            if sys.platform == "win32":
                for link_cand in (
                    ep_dir / "tools",
                    ep_dir / "project" / "assets" / "fonts",
                    ep_dir / "project" / "assets" / "audio",
                    ep_dir / "project" / "assets" / "stickers",
                    ep_dir / "project" / "assets" / "clippings",
                ):
                    if link_cand.exists() and getattr(os.lstat(link_cand), "st_reparse_tag", 0):
                        subprocess.run(["cmd", "/c", "rmdir", str(link_cand)], capture_output=True)
            shutil.rmtree(ep_dir)

        ignore_names = ["out", "work", "__pycache__", "*.pyc"]
        if args.tools_mode == "link":
            ignore_names.append("tools")
        shutil.copytree(
            template_dir,
            ep_dir,
            ignore=shutil.ignore_patterns(*ignore_names),
        )
        (ep_dir / "out").mkdir(parents=True, exist_ok=True)
        if args.tools_mode == "link":
            link_or_sync_dir(SCRIPTS_TOOLS, ep_dir / "tools")
        else:
            (ep_dir / "tools").mkdir(parents=True, exist_ok=True)
            for f in SCRIPTS_TOOLS.iterdir():
                if f.is_file() and f.name not in ("init_episode.py", "ingest_sticker.py", "render.js", "encode.py"):
                    shutil.copy2(f, ep_dir / "tools" / f.name)
            tools_lib = SCRIPTS_TOOLS.parent / "lib"
            if tools_lib.is_dir():
                shutil.copytree(
                    tools_lib,
                    ep_dir / "tools" / "lib",
                    dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                )

        if audio is not None:
            audio_dest = ep_dir / "assets" / "audio" / f"narration{audio.suffix.lower()}"
            audio_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(audio, audio_dest)

        for audio_sub in ("bgm", "sfx"):
            src_sub = ASSETS_ROOT / "audio" / audio_sub
            if src_sub.is_dir():
                dst_sub = ep_dir / "assets" / "audio" / audio_sub
                dst_sub.mkdir(parents=True, exist_ok=True)
                for f in sorted(src_sub.iterdir()):
                    if f.is_file():
                        shutil.copy2(f, dst_sub / f.name)

        if srt is not None:
            shutil.copy2(srt, ep_dir / "assets" / "narration.srt")
        if txt is not None:
            shutil.copy2(txt, ep_dir / "assets" / "narration.txt")
    finally:
        if staged_tts_tmp is not None:
            staged_tts_tmp.cleanup()

    meta_files = [
        src_dir / name
        for name in ("ground_truth.json", "audit_report.json")
        if (src_dir / name).is_file()
    ]
    if meta_files:
        work_dir = ep_dir / "work"
        work_dir.mkdir(parents=True, exist_ok=True)
        for mf in meta_files:
            shutil.copy2(mf, work_dir / mf.name)
        print(f"已复制 {len(meta_files)} 个事实卡/审计文件到: {work_dir}")

    sheets_dest = ep_dir / "assets" / "stickers" / "sheets"
    sheets_dest.mkdir(parents=True, exist_ok=True)
    shared_names = [s.strip() for s in args.shared.split(",") if s.strip()]
    for name in shared_names:
        matched = None
        for ext in (".png", ".webp"):
            cand = ASSETS_ROOT / "stickers" / "sheets" / f"{name}{ext}"
            if cand.exists():
                matched = cand
                break
        if matched is None:
            if name == OPTIONAL_NPC_SHEET:
                raise SystemExit(
                    f"公共素材库尚未入库可选 NPC 群演板: {ASSETS_ROOT / 'stickers' / 'sheets' / f'{name}.png'}；"
                    "请先生成同画风白底素材板并运行 scripts/pipeline/ingest_sticker.py 入库，"
                    "或省略 --shared 中的 char_npc。"
                )
            raise SystemExit(f"公共素材库中未找到: {name}")
        shutil.copy2(matched, sheets_dest / matched.name)

    cfg_path = ep_dir / "episode.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    default_title_suffix = "彩色贴纸风"
    default_top_label = "知识小实验"
    width, height = ORIENTATIONS[args.orientation]
    default_sub_chars = 26 if args.orientation == "landscape" else 15
    cfg["template"] = selected_template
    cfg["title"] = args.title or f"{args.slug} · {default_title_suffix}"
    cfg["topLabel"] = args.top_label or default_top_label
    cfg["outputName"] = f"{args.slug}.mp4"
    cfg["width"] = width
    cfg["height"] = height
    cfg["subtitleMaxCharsPerLine"] = default_sub_chars
    if audio_dest is not None:
        cfg["audio"] = f"assets/audio/{audio_dest.name}"
    cfg["bgm"] = DEFAULT_BGM_REL
    cfg["audioSource"] = resolved_audio_source
    if srt is not None:
        cfg["srt"] = "assets/narration.srt"
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 挂载 HyperFrames project/assets/（字体、音频、贴纸）并写入 project/meta.json
    proj_dir = ep_dir / "project"
    proj_assets = proj_dir / "assets"
    proj_assets.mkdir(parents=True, exist_ok=True)
    fonts_src = ASSETS_ROOT / "fonts"
    if fonts_src.is_dir():
        link_or_sync_dir(fonts_src, proj_assets / "fonts")
    for sub in ("audio", "stickers"):
        sub_src = ep_dir / "assets" / sub
        sub_src.mkdir(parents=True, exist_ok=True)
        link_or_sync_dir(sub_src, proj_assets / sub)
    meta_path = proj_dir / "meta.json"
    meta_path.write_text(
        json.dumps(
            {
                "id": args.slug,
                "name": cfg["title"],
                "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    print(f"已初始化剧集 ({selected_template} / {args.orientation} {width}×{height}, tools={args.tools_mode}): {ep_dir}")
    tool_env = os.environ.copy()
    tool_env["EPISODE_DIR"] = str(ep_dir.resolve())
    if audio_dest is not None and audio_dest.is_file():
        subprocess.run([sys.executable, str(ep_dir / "tools" / "build_timeline.py")], env=tool_env, check=True)
    else:
        print("未提供旁白音频（骨架模式）：跳过 build_timeline.py；放入 assets/audio/narration.* 后再运行即可生成时间轴。")
    if any(sheets_dest.iterdir()):
        subprocess.run([sys.executable, str(ep_dir / "tools" / "split_stickers.py"), "--force"], env=tool_env, check=True)
        subprocess.run([sys.executable, str(ep_dir / "tools" / "clean_stickers.py")], env=tool_env, check=True)
        subprocess.run([sys.executable, str(ep_dir / "tools" / "gen_sticker_index.py")], env=tool_env, check=True)
    # 若上游存在对应并发占坑记录，静默刷新状态为 producing（可选外部写稿技能；缺失时跳过）
    try:
        if ep_dir.parent.resolve() == (ROOT / "output").resolve():
            bsw_root = pathlib.Path(
                os.environ.get("BIQIAOBAO_SCRIPT_WRITER_DIR")
                or str(pathlib.Path.home() / ".agents" / "skills" / "biqiaobao-script-writer")
            ).expanduser()
            utils_dir = bsw_root / "scripts" / "utils"
            if utils_dir.is_dir():
                if str(utils_dir) not in sys.path:
                    sys.path.insert(0, str(utils_dir))
                from topic_claims import update_claim_status  # type: ignore
                update_claim_status(args.slug, "producing", style="sticker", create_if_missing=False)
    except Exception:  # noqa: BLE001 —— 可选外部技能钩子，任何异常均跳过
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
