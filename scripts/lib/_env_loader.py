# -*- coding: utf-8 -*-
"""极简 .env 加载器（纯标准库）：读取仓库根目录的 .env，不覆盖已存在的环境变量。

用途：让 `.env.example` 中列出的可选外部技能路径在复制为 `.env` 后即可被
`make_cover.py` / `init_episode.py` / `run_tool.py` / `doctor.py` 读取。
"""
from __future__ import annotations

import os
import pathlib


def load_repo_env(repo_root: pathlib.Path | None = None) -> None:
    """把 ``<repo_root>/.env`` 中的 KEY=VALUE 写入 ``os.environ``（仅当 KEY 尚未设置）。"""
    root = pathlib.Path(repo_root) if repo_root else pathlib.Path(__file__).resolve().parent.parent.parent
    env_path = root / ".env"
    if not env_path.is_file():
        return
    try:
        lines = env_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        key, value = s.split("=", 1)
        key = key.strip()
        value = value.split("#", 1)[0].strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value
