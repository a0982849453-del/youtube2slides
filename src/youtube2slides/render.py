"""第 3 步：把大綱 JSON 畫成 PowerPoint（.pptx）。

想換配色或字型，只要改最上面的 THEME 就好。
"""

from __future__ import annotations

import math
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from .transcript import parse_time

# ───────────── 配色與字型 ─────────────
THEME = {
    "dark": "17203D",     # 深色頁背景（封面、章節、結尾）
    "light": "FFFFFF",    # 內容頁背景
    "accent": "F2594B",   # 重點色（圓圈、數字）
    "accent2": "2F6FDB",  # 第二重點色（比較頁右側）
    "tint": "EEF1F7",     # 卡片底色
    "text": "232838",     # 內文
    "muted": "6A7086",    # 次要文字
    "on_dark": "FFFFFF",
    "on_dark_muted": "AEB5CC",
    "font": "Microsoft JhengHei",  # 微軟正黑體：Windows / Office 內建
}

W, H = 13.333, 7.5          # 16:9 寬螢幕（英吋）
MARGIN = 0.6
TITLE_Y, TITLE_H = 0.45, 0.95
BODY_TOP, BODY_BOTTOM = 1.75, 6.55


def rgb(hex_: str) -> RGBColor:
    return RGBColor.from_string(hex_)


# ───────────── 文字大小估算 ─────────────
def _text_units(text: str) -> float:
    """估算文字寬度（以「一個中文字 = 1」為單位）。"""
    units = 0.0
    for ch in text:
        if ord(ch) > 0x2E80:
            units += 1.0
        elif ch.isupper() or ch.isdigit():
            units += 0.62
        else:
            units += 0.5
    return units


def count_lines(text: str, w_in: float, pt: float) -> int:
    """估算 text 用 pt 字級放進寬 w_in 英吋的方框會排成幾行。"""
    per_line = max(1.0, (w_in * 72) / pt)  # 一行能放幾個「中文字寬」
    return sum(max(1, math.ceil(_text_units(p) / per_line)) for p in str(text).split("\n"))


def fit_size(text: str, w_in: float, h_in: float, max_pt: float, min_pt: float, spacing: float = 1.25,
             max_lines: int | None = None) -> float:
    """從 max_pt 往下試，找出能塞進 w×h 方框的字級。"""
    pt = max_pt
    while pt > min_pt:
        lines = count_lines(text, w_in, pt)
        if lines * pt * spacing / 72 <= h_in and (max_lines is None or lines <= max_lines):
            return pt
        pt -= 1
    return min_pt


# ───────────── 繪圖小工具 ─────────────
def _set_font(run, size: float, bold: bool, color: str, font: str):
    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.color.rgb = rgb(color)
    f.name = font
    # 中文字要另外指定 East Asian 字型，否則 PowerPoint 會用預設中文字型
    latin = run._r.get_or_add_rPr().find(qn("a:latin"))
    ea = latin.getnext()
    if ea is None or ea.tag != qn("a:ea"):
        ea = etree.SubElement(latin.getparent(), qn("a:ea"))
        latin.addnext(ea)
    ea.set("typeface", font)



def add_text(slide, x, y, w, h, text, size, *, bold=False, color=None, align=PP_ALIGN.LEFT,
             anchor=MSO_ANCHOR.TOP, link=None, name=None, spacing=1.15):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        box.name = name
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, line in enumerate(str(text).split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        run = p.add_run()
        run.text = line
        _set_font(run, size, bold, color or THEME["text"], THEME["font"])
    if link:
        # 連結掛在整個文字方塊上，而不是文字本身：
        # 文字連結會被 PowerPoint 強制改成藍色底線，在深色頁上看不清楚。
        box.click_action.hyperlink.address = link
    return box


def add_shape(slide, kind, x, y, w, h, fill, name=None):
    shp = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = rgb(fill)
    shp.line.fill.background()
    shp.shadow.inherit = False
    if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        shp.adjustments[0] = min(0.12, 0.12 / max(h, 0.5) * 1.2)
    if name:
        shp.name = name
    return shp


def badge(slide, x, y, d, label, fill=None, color=None, size=None):
    """重點色圓圈 + 置中文字：整份簡報重複出現的視覺元素。"""
    c = add_shape(slide, MSO_SHAPE.OVAL, x, y, d, d, fill or THEME["accent"], name="badge")
    tf = c.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = str(label)
    _set_font(run, size or d * 30, True, color or THEME["on_dark"], THEME["font"])
    return c


def background(slide, hex_: str):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = rgb(hex_)


# ───────────── 簡報產生器 ─────────────
class Deck:
    def __init__(self, outline: dict):
        self.o = outline
        self.video = outline.get("video", {})
        self.prs = Presentation()
        self.prs.slide_width = Inches(W)
        self.prs.slide_height = Inches(H)
        self.blank = self.prs.slide_layouts[6]
        self.section_no = 0

    # 共用 ---------------------------------------------------------------
    def new_slide(self, dark=False, notes=None):
        s = self.prs.slides.add_slide(self.blank)
        background(s, THEME["dark"] if dark else THEME["light"])
        if notes:
            s.notes_slide.notes_text_frame.text = notes
        return s

    def title(self, s, text, dark=False):
        size = fit_size(text, W - 2 * MARGIN, TITLE_H, 34, 24)
        add_text(s, MARGIN, TITLE_Y, W - 2 * MARGIN, TITLE_H, text, size, bold=True,
                 color=THEME["on_dark"] if dark else THEME["text"], anchor=MSO_ANCHOR.MIDDLE, name="title")

    def footer(self, s, stamp=None, dark=False):
        n = len(self.prs.slides)
        muted = THEME["on_dark_muted"] if dark else THEME["muted"]
        add_text(s, W - MARGIN - 1.0, 6.9, 1.0, 0.3, str(n), 11, color=muted, align=PP_ALIGN.RIGHT, name="page")
        sec = parse_time(stamp)
        if sec is not None and self.video.get("url"):
            add_text(s, MARGIN, 6.9, 4.0, 0.3, f"▶ 影片 {stamp}", 11, color=muted,
                     link=f"{self.video['url']}&t={sec}s", name="timestamp")

    # 各版型 -------------------------------------------------------------
    def cover(self):
        s = self.new_slide(dark=True)
        add_text(s, MARGIN + 0.1, 0.9, 7.5, 0.4, "YouTube 影片重點整理", 16, bold=True, color=THEME["accent"])
        title = self.o.get("title") or self.video.get("title", "")
        add_text(s, MARGIN + 0.1, 1.6, 8.2, 2.6, title, fit_size(title, 8.2, 2.6, 48, 30), bold=True,
                 color=THEME["on_dark"], anchor=MSO_ANCHOR.BOTTOM, spacing=1.1)
        sub = self.o.get("subtitle", "")
        add_text(s, MARGIN + 0.1, 4.45, 8.2, 1.1, sub, fit_size(sub, 8.2, 1.1, 22, 16), color=THEME["on_dark_muted"])
        src = " · ".join(x for x in [self.video.get("channel"), self.video.get("title")] if x)
        if src:
            add_text(s, MARGIN + 0.1, 6.3, 8.2, 0.6, "原始影片：" + src, 12, color=THEME["on_dark_muted"],
                     link=self.video.get("url"))
        # 右側大圓 + 播放鍵
        add_shape(s, MSO_SHAPE.OVAL, 9.35, 2.0, 3.2, 3.2, THEME["accent"], name="play-circle")
        tri = add_shape(s, MSO_SHAPE.ISOSCELES_TRIANGLE, 10.45, 2.95, 1.3, 1.3, THEME["on_dark"], name="play")
        tri.rotation = 90

    def agenda(self, sections):
        s = self.new_slide()
        self.title(s, "今天的內容")
        cols = 1 if len(sections) <= 4 else 2
        rows = math.ceil(len(sections) / cols)
        col_w = (W - 2 * MARGIN - 0.5 * (cols - 1)) / cols
        row_h = min(1.15, (BODY_BOTTOM - BODY_TOP) / rows)
        for i, name in enumerate(sections):
            c, r = divmod(i, rows)
            x = MARGIN + c * (col_w + 0.5)
            y = BODY_TOP + r * row_h
            card = add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, col_w, row_h - 0.25, THEME["tint"])
            card.name = f"agenda-{i + 1}"
            d = min(0.6, row_h - 0.45)
            badge(s, x + 0.25, y + (row_h - 0.25 - d) / 2, d, i + 1)
            tw = col_w - d - 0.7
            add_text(s, x + d + 0.5, y, tw, row_h - 0.25, name, fit_size(name, tw, row_h - 0.35, 22, 16),
                     bold=True, anchor=MSO_ANCHOR.MIDDLE)
        self.footer(s)

    def section(self, d):
        self.section_no += 1
        s = self.new_slide(dark=True, notes=d.get("notes"))
        badge(s, MARGIN + 0.1, 2.55, 2.1, f"{self.section_no:02d}", size=54)
        t = d.get("title", "")
        add_text(s, 3.4, 2.2, W - 3.4 - MARGIN, 2.8, t, fit_size(t, W - 4.0, 2.8, 44, 30), bold=True,
                 color=THEME["on_dark"], anchor=MSO_ANCHOR.MIDDLE)
        self.footer(s, d.get("timestamp"), dark=True)

    def bullets(self, d):
        items = [b for b in d.get("bullets", []) if str(b).strip()][:6]
        s = self.new_slide(notes=d.get("notes"))
        self.title(s, d.get("title", ""))
        gap = 0.22
        row_h = min(1.25, (BODY_BOTTOM - BODY_TOP - gap * (len(items) - 1)) / max(1, len(items)))
        tw = W - 2 * MARGIN - 1.35
        size = min(fit_size(str(b), tw, row_h - 0.2, 22, 15) for b in items) if items else 20
        for i, text in enumerate(items):
            y = BODY_TOP + i * (row_h + gap)
            add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, MARGIN, y, W - 2 * MARGIN, row_h, THEME["tint"],
                      name=f"point-{i + 1}")
            dd = min(0.55, row_h - 0.3)
            badge(s, MARGIN + 0.3, y + (row_h - dd) / 2, dd, i + 1)
            add_text(s, MARGIN + 1.1, y + 0.08, tw, row_h - 0.16, text, size, anchor=MSO_ANCHOR.MIDDLE)
        self.footer(s, d.get("timestamp"))

    def steps(self, d):
        items = [x for x in d.get("steps", []) if isinstance(x, dict)][:5]
        s = self.new_slide(notes=d.get("notes"))
        self.title(s, d.get("title", ""))
        n = max(1, len(items))
        gap = 0.35
        cw = (W - 2 * MARGIN - gap * (n - 1)) / n
        dd = 0.9
        tw = cw - 0.5
        tsize = min(fit_size(str(x.get("title", "")), tw, 0.9, 22, 15) for x in items) if items else 20
        bsize = min(fit_size(str(x.get("text", "")), tw, 2.0, 20, 14) for x in items) if items else 18
        body_h = max(count_lines(x.get("text", ""), tw, bsize) for x in items) * bsize * 1.3 / 72 if items else 1
        card_h = 1.3 + body_h + 0.4
        group_h = dd + 0.3 + card_h
        cy = BODY_TOP + max(0.0, (BODY_BOTTOM - BODY_TOP - group_h) / 2)
        # 串起所有圓圈的連接線
        if n > 1:
            add_shape(s, MSO_SHAPE.RECTANGLE, MARGIN + cw / 2, cy + dd / 2 - 0.03, (n - 1) * (cw + gap), 0.06,
                      THEME["tint"], name="connector")
        card_y = cy + dd + 0.3
        for i, it in enumerate(items):
            x = MARGIN + i * (cw + gap)
            badge(s, x + (cw - dd) / 2, cy, dd, i + 1, size=26)
            add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, card_y, cw, card_h, THEME["tint"], name=f"step-{i + 1}")
            add_text(s, x + 0.25, card_y + 0.3, cw - 0.5, 0.9, it.get("title", ""), tsize, bold=True,
                     align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
            add_text(s, x + 0.25, card_y + 1.3, tw, body_h + 0.2, it.get("text", ""), bsize,
                     color=THEME["muted"], spacing=1.2)
        self.footer(s, d.get("timestamp"))

    def compare(self, d):
        s = self.new_slide(notes=d.get("notes"))
        self.title(s, d.get("title", ""))
        gap = 0.5
        cw = (W - 2 * MARGIN - gap) / 2
        sides = [(d.get("left") or {}, THEME["accent"]), (d.get("right") or {}, THEME["accent2"])]
        all_points = [str(p) for side, _ in sides for p in side.get("points", [])]
        psize = min((fit_size(p, cw - 1.2, 0.85, 19, 14) for p in all_points), default=18)
        n_pts = max((len(side.get("points", [])[:4]) for side, _ in sides), default=1)
        card_h = min(BODY_BOTTOM - BODY_TOP, 1.4 + n_pts * 0.95 + 0.2)
        for i, (side, color) in enumerate(sides):
            x = MARGIN + i * (cw + gap)
            add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, BODY_TOP, cw, card_h, THEME["tint"],
                      name=f"compare-{'left' if i == 0 else 'right'}")
            head = add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x + 0.3, BODY_TOP + 0.3, cw - 0.6, 0.8, color)
            head.name = "heading"
            h = side.get("heading", "")
            add_text(s, x + 0.3, BODY_TOP + 0.3, cw - 0.6, 0.8, h, fit_size(h, cw - 0.9, 0.7, 24, 16),
                     bold=True, color=THEME["on_dark"], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
            for j, p in enumerate(side.get("points", [])[:4]):
                y = BODY_TOP + 1.4 + j * 0.95
                add_shape(s, MSO_SHAPE.OVAL, x + 0.45, y + 0.3, 0.22, 0.22, color, name="dot")
                add_text(s, x + 0.9, y, cw - 1.2, 0.85, p, psize, anchor=MSO_ANCHOR.MIDDLE)
        self.footer(s, d.get("timestamp"))

    def stats(self, d):
        items = [x for x in d.get("stats", []) if isinstance(x, dict)][:4]
        s = self.new_slide(notes=d.get("notes"))
        self.title(s, d.get("title", ""))
        n = max(1, len(items))
        gap = 0.4
        cw = (W - 2 * MARGIN - gap * (n - 1)) / n
        top, ch = BODY_TOP + 0.4, 3.9
        vsize = min(fit_size(str(x.get("value", "")), cw - 0.5, 1.5, 66, 28, spacing=1.0, max_lines=1) for x in items) if items else 60
        lsize = min(fit_size(str(x.get("label", "")), cw - 0.6, 1.4, 20, 14) for x in items) if items else 18
        for i, it in enumerate(items):
            x = MARGIN + i * (cw + gap)
            add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, top, cw, ch, THEME["tint"], name=f"stat-{i + 1}")
            add_text(s, x + 0.25, top + 0.5, cw - 0.5, 1.6, it.get("value", ""), vsize, bold=True,
                     color=THEME["accent"], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, spacing=1.0)
            add_text(s, x + 0.3, top + 2.25, cw - 0.6, 1.4, it.get("label", ""), lsize,
                     color=THEME["text"], align=PP_ALIGN.CENTER)
        self.footer(s, d.get("timestamp"))

    def quote(self, d):
        s = self.new_slide(dark=True, notes=d.get("notes"))
        q = d.get("quote") or d.get("title", "")
        add_text(s, MARGIN + 0.2, 0.7, 2.0, 2.0, "“", 150, bold=True, color=THEME["accent"], spacing=1.0)
        add_text(s, 1.6, 2.0, W - 3.2, 3.3, q, fit_size(q, W - 3.2, 3.3, 36, 22), bold=True,
                 color=THEME["on_dark"], anchor=MSO_ANCHOR.MIDDLE, spacing=1.3)
        if d.get("speaker"):
            add_text(s, 1.6, 5.5, W - 3.2, 0.5, "— " + d["speaker"], 18, color=THEME["on_dark_muted"])
        self.footer(s, d.get("timestamp"), dark=True)

    def closing(self):
        items = [t for t in self.o.get("takeaways", []) if str(t).strip()][:5]
        if not items:
            return
        s = self.new_slide(dark=True)
        self.title(s, "看完要帶走的重點", dark=True)
        gap = 0.25
        row_h = min(0.95, (6.3 - BODY_TOP - gap * (len(items) - 1)) / len(items))
        size = min(fit_size(str(t), W - 2 * MARGIN - 1.0, row_h, 22, 15) for t in items)
        for i, t in enumerate(items):
            y = BODY_TOP + i * (row_h + gap)
            dd = min(0.5, row_h)
            badge(s, MARGIN, y + (row_h - dd) / 2, dd, "✓", size=dd * 32)
            add_text(s, MARGIN + 0.85, y, W - 2 * MARGIN - 1.0, row_h, t, size, color=THEME["on_dark"],
                     anchor=MSO_ANCHOR.MIDDLE)
        if self.video.get("url"):
            add_text(s, MARGIN, 6.9, 8.0, 0.3, "原始影片：" + self.video["url"], 11,
                     color=THEME["on_dark_muted"], link=self.video["url"])

    # 組合 ---------------------------------------------------------------
    def build(self) -> Presentation:
        slides = self.o.get("slides", [])
        self.cover()
        sections = [x.get("title", "") for x in slides if x.get("type") == "section"]
        if len(sections) >= 2:
            self.agenda(sections)
        draw = {"section": self.section, "bullets": self.bullets, "steps": self.steps,
                "compare": self.compare, "stats": self.stats, "quote": self.quote}
        for d in slides:
            draw.get(d.get("type"), self.bullets)(d)
        self.closing()
        return self.prs


def render(outline: dict, out_path: Path) -> Path:
    prs = Deck(outline).build()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out_path)
    return out_path
