#!/usr/bin/env python3
"""
Render a set of intro slides (1080x1920) using the same gradient/background
style as the daily report images. Input is a lightweight Markdown with sections
separated by `---` and headings written as `## Page N · Title`.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import List, Tuple

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = {
    # Prioritize Simplified Chinese faces within the TTC (index 2) to avoid mixed variants.
    # Fall back to the mono face (index 7) and then generic serif/sans.
    "regular": [
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),  # SC
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 7),  # Mono SC
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ],
    "bold": [
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2),  # SC
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 7),  # Mono SC
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    "emoji": [
        "fonts/NotoSansSymbols2-Regular.ttf",
    ],
    "emoji_bold": [
        "fonts/NotoSansSymbols2-Bold.ttf",
    ],
}

ACCENT = (60, 120, 255)
FG = (40, 60, 80)
FG_LIGHT = (110, 130, 150)
LETTER_SPACING = 2
PUNCTUATION_NONBREAK = set("，,。．.、；;：:！？!?）)]】》）」「』」››")
EMOJI_RANGES = [
    (0x1F300, 0x1F5FF),
    (0x1F600, 0x1F64F),
    (0x1F680, 0x1F6FF),
    (0x1F700, 0x1F77F),
    (0x1F780, 0x1F7FF),
    (0x1F800, 0x1F8FF),
    (0x1F900, 0x1F9FF),
    (0x1FA70, 0x1FAFF),
    (0x2600, 0x26FF),
    (0x2700, 0x27BF),
    (0x1F1E6, 0x1F1FF),  # flags
    (0x1F191, 0x1F251),
    (0x1F004, 0x1F004),
    (0x1F0CF, 0x1F0CF),
    (0x1F201, 0x1F2FF),
]
EMOJI_DRAW_MAP = {"❌": "✖"}  # ensure these render visibly
EMOJI_COLOR = (220, 60, 60)


def _load_font(size: int, weight: str = "regular") -> ImageFont.FreeTypeFont:
    """Load a font that supports Chinese if present, fallback to default."""
    seen = set()
    for key in (weight, "regular"):
        for path in FONT_CANDIDATES.get(key, []):
            font_path = path
            index = 0
            if isinstance(path, tuple):
                font_path, index = path
            if not font_path or (font_path, index) in seen:
                continue
            seen.add((font_path, index))
            if Path(font_path).exists():
                try:
                    return ImageFont.truetype(font_path, size=size, index=index)
                except Exception:
                    continue
    return ImageFont.load_default()


def render_background(width: int = 1080, height: int = 1920) -> Image.Image:
    """Generate the light gradient background used by daily reports."""
    img = Image.new("RGB", (width, height), "#eef3f8")
    draw = ImageDraw.Draw(img)

    top_color = (245, 248, 252)
    bottom_color = (180, 198, 215)

    height_div = max(1, height - 1)
    for y in range(height):
        ratio = y / height_div
        r = int(top_color[0] * (1 - ratio) + bottom_color[0] * ratio)
        g = int(top_color[1] * (1 - ratio) + bottom_color[1] * ratio)
        b = int(top_color[2] * (1 - ratio) + bottom_color[2] * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    last_panel_color = None
    panel_height = 0
    panel_top = height - panel_height
    panel_div = max(1, panel_height - 1)
    for y in range(panel_top, height):
        ratio = (y - panel_top) / panel_div if panel_div else 0
        c = (
            int(230 * (1 - ratio) + 190 * ratio),
            int(237 * (1 - ratio) + 195 * ratio),
            int(246 * (1 - ratio) + 210 * ratio),
        )
        draw.line([(0, y), (width, y)], fill=c)
        last_panel_color = c

    if last_panel_color:
        draw.rectangle([(0, height - 2), (width, height - 1)], fill=last_panel_color)

    return img


def _draw_centered(draw: ImageDraw.ImageDraw, text: str, y_pos: int, font, fill, canvas_width: int) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    draw.text(((canvas_width - w) / 2, y_pos), text, fill=fill, font=font)
    return y_pos + h


def _draw_centered_wrapped(
    draw: ImageDraw.ImageDraw,
    text: str,
    y_pos: int,
    font,
    fill,
    canvas_width: int,
    max_width: int,
    line_spacing: int = 8,
    emoji_font=None,
) -> int:
    lines = _wrap_to_width(draw, text, font, max_width, emoji_font)
    for idx, line in enumerate(lines):
        w = _measure_with_spacing(draw, line, font, 0, emoji_font)
        h = font.size
        x = (canvas_width - w) / 2
        for i, ch in enumerate(line):
            f = _select_font_for_char(ch, font, None, emoji_font)
            draw.text((x, y_pos), ch, fill=fill, font=f)
            x += draw.textlength(ch, font=f)
        if idx < len(lines) - 1:
            y_pos += h
            y_pos += line_spacing
    y_pos += h
    return y_pos


def _is_emoji(ch: str) -> bool:
    cp = ord(ch)
    return ch in EMOJI_DRAW_MAP or any(start <= cp <= end for start, end in EMOJI_RANGES)


def _select_font_for_char(ch: str, font, font_bold=None, emoji_font=None, is_bold: bool = False):
    if emoji_font and _is_emoji(ch):
        return emoji_font
    if is_bold and font_bold:
        return font_bold
    return font


def _measure_with_spacing(
    draw: ImageDraw.ImageDraw,
    text: str,
    font,
    spacing: int,
    emoji_font=None,
    is_bold: bool = False,
    font_bold=None,
) -> float:
    """Measure text width accounting for per-character spacing and emoji fallback."""
    if not text:
        return 0
    total = 0
    for i, ch in enumerate(text):
        draw_ch = EMOJI_DRAW_MAP.get(ch, ch)
        f = _select_font_for_char(ch, font, font_bold, emoji_font, is_bold)
        total += draw.textlength(draw_ch, font=f)
        if i < len(text) - 1:
            total += spacing
    return total


def _draw_text_with_spacing(
    draw: ImageDraw.ImageDraw,
    text: str,
    x: float,
    y: float,
    font,
    fill,
    spacing: int,
    emoji_font=None,
    is_bold: bool = False,
    font_bold=None,
) -> float:
    """Draw text char-by-char with spacing and emoji fallback. Returns new x."""
    for i, ch in enumerate(text):
        draw_ch = EMOJI_DRAW_MAP.get(ch, ch)
        f = _select_font_for_char(ch, font, font_bold, emoji_font, is_bold)
        draw.text((x, y), draw_ch, fill=EMOJI_COLOR if ch in EMOJI_DRAW_MAP else fill, font=f)
        x += draw.textlength(draw_ch, font=f)
        if i < len(text) - 1:
            x += spacing
    return x


def _wrap_to_width(draw: ImageDraw.ImageDraw, text: str, font, max_width: int, emoji_font=None) -> List[str]:
    """Wrap a single line into multiple lines that fit within max_width."""
    if not text:
        return [""]

    words = re.findall(r"\S+\s*|\s", text) or [text]

    tokens: List[str] = []
    for word in words:
        tokens.extend(
            [seg for seg, _ in _split_token_to_width(word, False, draw, font, None, emoji_font, max_width)]
        )
    tokens = _merge_punctuation_tokens(tokens)

    lines: List[str] = []
    buf = ""
    current_width = 0

    for word in tokens:
        w = _measure_with_spacing(draw, word, font, LETTER_SPACING, emoji_font, False, None)
        if buf and current_width + w > max_width:
            lines.append(buf.rstrip())
            buf = word
            current_width = w
        else:
            buf += word
            current_width += w

    if buf:
        lines.append(buf.rstrip())
    return lines


def _merge_punctuation_tokens(tokens: List[str]) -> List[str]:
    """Attach leading punctuation tokens to the previous token to avoid dangling marks."""
    merged: List[str] = []
    for token in tokens:
        if not token:
            continue
        stripped = token.lstrip()
        if stripped and stripped[0] in PUNCTUATION_NONBREAK and merged:
            merged[-1] += token
        else:
            merged.append(token)
    return merged


def _merge_punctuation_tokens_rich(tokens: List[Tuple[str, bool]]) -> List[Tuple[str, bool]]:
    """Attach leading punctuation tokens to the previous token, preserving style of previous."""
    merged: List[Tuple[str, bool]] = []
    for token, is_bold in tokens:
        if not token:
            continue
        stripped = token.lstrip()
        if stripped and stripped[0] in PUNCTUATION_NONBREAK and merged:
            prev_text, prev_bold = merged[-1]
            merged[-1] = (prev_text + token, prev_bold)
        else:
            merged.append((token, is_bold))
    return merged


def _split_inline_bold(text: str) -> List[Tuple[str, bool]]:
    """Split text into (segment, is_bold) pairs based on **bold** markers."""
    segments: List[Tuple[str, bool]] = []
    idx = 0
    while idx < len(text):
        start = text.find("**", idx)
        if start == -1:
            if idx < len(text):
                segments.append((text[idx:], False))
            break
        end = text.find("**", start + 2)
        if end == -1:
            segments.append((text[idx:], False))
            break
        if start > idx:
            segments.append((text[idx:start], False))
        segments.append((text[start + 2 : end], True))
        idx = end + 2
    if not segments:
        return [("", False)]
    return segments


def _split_token_to_width(
    word: str,
    is_bold: bool,
    draw: ImageDraw.ImageDraw,
    font,
    font_bold,
    emoji_font,
    max_width: int,
) -> List[Tuple[str, bool]]:
    """Break long tokens (no spaces) so they still respect max_width."""
    if _measure_with_spacing(draw, word, font, LETTER_SPACING, emoji_font, is_bold, font_bold) <= max_width:
        return [(word, is_bold)]

    parts: List[Tuple[str, bool]] = []
    buf = ""
    for ch in word:
        trial = buf + ch
        if (
            _measure_with_spacing(draw, trial, font, LETTER_SPACING, emoji_font, is_bold, font_bold) <= max_width
            or not buf
        ):
            buf = trial
        else:
            parts.append((buf, is_bold))
            buf = ch
    if buf:
        parts.append((buf, is_bold))
    return parts


def _wrap_rich_line(
    draw: ImageDraw.ImageDraw,
    line: str,
    font_regular,
    font_bold,
    max_width: int,
    emoji_font,
) -> List[List[Tuple[str, bool]]]:
    """Wrap a line that may contain bold markup into drawable segments."""
    segments = _split_inline_bold(line)

    tokens: List[Tuple[str, bool]] = []
    for raw_text, is_bold in segments:
        if raw_text == "":
            continue
        words = re.findall(r"\S+\s*|\s", raw_text) or [raw_text]
        for word in words:
            font = font_bold if is_bold else font_regular
            tokens.extend(_split_token_to_width(word, is_bold, draw, font, font_bold, emoji_font, max_width))
    tokens = _merge_punctuation_tokens_rich(tokens)

    if not tokens:
        return [[("", False)]]

    lines: List[List[Tuple[str, bool]]] = []
    current: List[Tuple[str, bool]] = []
    current_width = 0

    for word, is_bold in tokens:
        font = font_bold if is_bold else font_regular
        word_width = _measure_with_spacing(draw, word, font, LETTER_SPACING, emoji_font, is_bold, font_bold)
        if current and current_width + word_width > max_width:
            lines.append(current)
            current = [(word, is_bold)]
            current_width = word_width
        else:
            current.append((word, is_bold))
            current_width += word_width

    if current:
        lines.append(current)
    return lines


def _localize_page_prefix(title: str) -> str:
    """Convert leading 'Page N' to a Chinese-style list prefix like '1、'."""
    match = re.match(r"^Page\s*(\d+)\s*[·\\.:-]?\s*(.*)$", title, flags=re.IGNORECASE)
    if not match:
        return title
    num = int(match.group(1))
    rest = match.group(2)

    localized_prefix = f"{num}、"
    return f"{localized_prefix}{rest}" if rest else localized_prefix


def render_page(background: Image.Image, main_title: str, page_title: str, body_lines: List[str], output_path: Path) -> None:
    """Render a single intro page onto the provided background."""
    img = background.copy()
    draw = ImageDraw.Draw(img)

    font_title = _load_font(70)
    font_main_title = _load_font(69)
    font_body = _load_font(42)
    font_body_bold = _load_font(42, weight="bold")
    font_footer = _load_font(28)
    font_emoji_title = _load_font(font_title.size, weight="emoji")
    font_emoji_body = _load_font(font_body.size, weight="emoji")

    title_max_width = img.width - 180

    y = 140
    y = _draw_centered_wrapped(
        draw, main_title, y, font_main_title, FG, img.width, title_max_width, emoji_font=font_emoji_title
    )
    y += 100

    x_start = 120
    max_width = img.width - x_start * 2
    subtitle_lines = _wrap_to_width(draw, page_title, font_title, max_width, emoji_font=font_emoji_title)
    for idx, line in enumerate(subtitle_lines):
        _draw_text_with_spacing(
            draw, line, x_start, y, font_title, ACCENT, spacing=0, emoji_font=font_emoji_title
        )
        y += font_title.size + 6
    y += 60
    y += 80

    for line in body_lines:
        wrapped = _wrap_rich_line(draw, line, font_body, font_body_bold, max_width, font_emoji_body)
        for segs in wrapped:
            x = x_start
            for text, is_bold in segs:
                base_font = font_body_bold if is_bold else font_body
                x = _draw_text_with_spacing(
                    draw,
                    text,
                    x,
                    y,
                    base_font,
                    FG,
                    spacing=LETTER_SPACING,
                    emoji_font=font_emoji_body,
                    is_bold=is_bold,
                    font_bold=font_body_bold,
                )
            y += font_body.size + 12
        y += 8

    footer_text = "策略分享介绍 · 不构成投资建议"
    footer_bbox = draw.textbbox((0, 0), footer_text, font=font_footer)
    footer_w = footer_bbox[2] - footer_bbox[0]
    draw.text(((img.width - footer_w) / 2, img.height - 120), footer_text, fill=FG_LIGHT, font=font_footer)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path)


def parse_intro_markdown(md_path: Path) -> Tuple[str, List[Tuple[str, List[str]]]]:
    """
    Extract main title and pages from a Markdown file.
    - `# Title` sets the main title.
    - `## Page N · ...` starts a page.
    - `---` ends the current page (optional after the last one).
    """
    text = md_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    main_title = "Intro"
    pages: List[Tuple[str, List[str]]] = []
    current_title = None
    current_body: List[str] = []

    def flush():
        nonlocal current_title, current_body
        if current_title:
            pages.append((current_title, current_body))
        current_title = None
        current_body = []

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("# "):
            main_title = line[2:].strip()
            continue
        if line.startswith("## "):
            flush()
            raw_title = line[3:].strip()
            current_title = _localize_page_prefix(raw_title)
            continue
        if line.startswith("---"):
            flush()
            continue
        current_body.append(line)

    flush()
    return main_title, pages


def main():
    parser = argparse.ArgumentParser(description="Render intro slides with the daily-report image style.")
    parser.add_argument("markdown", type=Path, help="Path to the intro markdown (e.g. intro.md)")
    parser.add_argument("--output", type=Path, default=Path("output"), help="Directory to write PNGs")
    args = parser.parse_args()

    if not args.markdown.exists():
        raise SystemExit(f"Markdown file not found: {args.markdown}")

    main_title, pages = parse_intro_markdown(args.markdown)
    if not pages:
        raise SystemExit("No pages found in markdown (need '## Page ...' headings).")

    background = render_background()
    output_dir = args.output
    output_dir.mkdir(parents=True, exist_ok=True)

    for idx, (title, body) in enumerate(pages, start=1):
        filename = f"page-{idx:02d}.png"
        render_page(background, main_title, title, body, output_dir / filename)
        print(f"[ok] {filename}")


if __name__ == "__main__":
    main()
