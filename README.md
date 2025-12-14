# Martingale Intro Slides

使用 daily report 同款渐变背景生成项目介绍图（1080x1920，竖版）。输入为轻量 Markdown，`---` 分页，`## Page N · Title` 为页标题。

## 快速使用
- 安装依赖：`pip install pillow`
- 生成：`python render_intro.py intro.md --output output`
- 输出：`output/page-01.png`、`page-02.png` 等（与日常报告风格一致）

## Markdown 结构
```md
# Main Title

## Page 1 · What
行文……

---
## Page 2 · Entry
行文……
```

## 自定义
- 颜色/尺寸：修改 `ACCENT`/`FG`/`FG_LIGHT` 或 `render_background()`。
- 字体：脚本会自动寻找 Noto/思源；可设置环境变量 `REPORT_FONT` 指向自定义字体。
- 输出目录：`--output` 切换，默认 `output/`。
