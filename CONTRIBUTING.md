# 贡献指南

## 提交前自检

1. `python scripts/doctor.py` 硬性项通过（Python >= 3.10、Pillow）。
2. `python scripts/ci_check.py` 四道闸全绿（`ALL PASSED`）。
3. 不提交 `.env`、`assets/stickers/`、`assets/audio/`、`assets/fonts/`、`output/`、`raw/` 等大文件或密钥。
4. 新增/修改脚本后，`python -m py_compile <file>` 通过。
5. 不引入任何个人路径、私有仓库名或版权素材。

## 代码风格

- 文件编码 UTF-8；命名自解释，避免魔法值。
- 外部输入必须校验；不得硬编码密钥、密码、令牌或本机绝对路径。
- 只做需求必要的最小修改，不顺手重构无关代码。
- 跨平台优先：路径使用 `pathlib`，字体/可执行文件缺失时给出可读的降级或提示。

## 提交信息

简洁说明「做了什么、为什么」。涉及行为变化请同步更新 `AGENTS.md` 或相关文档。
