#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_cover_contract_fallback.py — 内置封面文字合规与双安全区几何兜底实现（纯标准库，零外部依赖）。

当可选外部技能 `biqiaobao-cover-generator` 未安装时（或通过
`BIQIAOBAO_COVER_GENERATOR_DIR` 指定的契约模块不可用），`scripts/tools/make_cover.py`
会自动回退到本模块，保证克隆即可渲染封面。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

#: 封面文字省略号截断硬拦截正则（永久生效，不受 --allow-web3 豁免）
COVER_ELLIPSIS_RE = re.compile(r"…|\.{3}")

#: 国内封面 OCR 防限流高危词/币面符号正则
COVER_FORBIDDEN_TEXT_RE = re.compile(
    r"web\s*3|[$＄₿]"
    r"|(?<![A-Za-z0-9])(?:BTC|ETH|USDT|USDC|SOL|BNB|DeFi|MEV|DEX|CEX|NFT|ICO|IDO)(?![A-Za-z0-9])"
    r"|(?:出|买|卖)\s*U(?![A-Za-z0-9])"
    r"|币圈|炒币|买币|发币|代币|虚拟货币|虚拟币|加密货币|数字货币|比特币|以太坊|泰达币|交易所|空气币|山寨币|空投"
    r"|永续合约|合约交易|开合约|链上|区块链|撸毛|土狗|盘口|庄家|资金池"
    r"|暴富|稳赚|保本|翻倍|带单|割韭菜|资金盘|抄底|内幕消息|内部消息",
    re.IGNORECASE,
)

#: 双安全区母版居中无损裁切几何常量
DUAL_SAFE_ZONES: Dict[str, Dict[str, Any]] = {
    "9:16": {
        "canvas": (1080, 1920),
        "safe_ratio": "3:4",
        "safe_box": (0, 240, 1080, 1680),
        "crop_filename": "cover_3_4.png",
        "qa_filename": "qa_vertical_safezone.png",
    },
    "16:9": {
        "canvas": (1920, 1080),
        "safe_ratio": "4:3",
        "safe_box": (240, 0, 1680, 1080),
        "crop_filename": "cover_4_3.png",
        "qa_filename": "qa_horizontal_safezone.png",
    },
    "3:4": {
        "canvas": (1080, 1440),
        "safe_ratio": "3:4",
        "safe_box": (0, 0, 1080, 1440),
        "crop_filename": "cover_3_4.png",
        "qa_filename": "qa_3_4_safezone.png",
    },
}

#: 双安全区母版交付规格（存在性检查用）
REQUIRED_COVER_SPECS: Tuple[Dict[str, Any], ...] = (
    {
        "key": "cover_9_16",
        "filename": "cover_9_16.png",
        "meta_key": "vertical_9_16",
        "dimensions": [1080, 1920],
        "ratio": "9:16",
        "compat_ratio": "3:4",
        "safe_box": [0, 240, 1080, 1680],
        "rule_missing": "DELIVERABLE_COVER_9_16_MISSING",
        "label": "9:16 竖版双安全区封面（兼容 3:4）",
        "manifest_desc": "竖版双安全区母版 (9:16 居中兼容 3:4)",
        "legacy_filenames": ["cover_3_4.png"],
    },
    {
        "key": "cover_16_9",
        "filename": "cover_16_9.png",
        "meta_key": "landscape_16_9",
        "dimensions": [1920, 1080],
        "ratio": "16:9",
        "compat_ratio": "4:3",
        "safe_box": [240, 0, 1680, 1080],
        "rule_missing": "DELIVERABLE_COVER_16_9_MISSING",
        "label": "16:9 横版双安全区封面（兼容 4:3）",
        "manifest_desc": "横版双安全区母版 (16:9 居中兼容 4:3)",
        "legacy_filenames": [],
    },
)


def check_cover_text_issues(*texts: str, allow_web3: bool = False) -> List[str]:
    """返回封面文字合规问题清单（空列表表示通过）；永久拦截省略号截断，国内默认拦截高危限流词/币面符号。"""
    issues: List[str] = []
    for txt in texts:
        if not txt:
            continue
        if COVER_ELLIPSIS_RE.search(txt):
            issues.append(
                f"封面文字包含省略号截断（严禁机械截断与 `…` / `...`），请语义提炼为完整短句: {txt!r}"
            )
    if allow_web3:
        return issues
    for txt in texts:
        if not txt:
            continue
        m = COVER_FORBIDDEN_TEXT_RE.search(txt)
        if m:
            issues.append(
                f"封面文字包含高危限流词/符号 '{m.group(0)}'（国内平台防 OCR 限流默认拦截，海外/特例可传 --allow-web3 放行），"
                f"请改用「知识小实验」「机制拆解」「科普图解」等纯中文生活化表达: {txt!r}"
            )
    return issues


def assert_cover_text_compliant(*texts: str, allow_web3: bool = False) -> None:
    """校验封面文字合规性，不通过则抛出 ValueError。"""
    issues = check_cover_text_issues(*texts, allow_web3=allow_web3)
    if issues:
        raise ValueError(issues[0])
