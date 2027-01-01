#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Convert a Markdown thesis draft into a formatted Word document.

Design goals for Chinese economics theses:

* Markdown is the single source; the .docx is generated, never hand-edited.
* Chinese/Latin fonts are set separately (``w:eastAsia``), body text is 小四
  with 1.5 line spacing and a real two-character first-line indent.
* Headings use Word's built-in Heading 1-3 styles, so a TOC field works.
* Tables become three-line tables, with the caption above and notes below.
* An extracted template profile (``extract_template_spec.py --profile``) can
  supply page size, margins, fonts and sizes.

Tables and equations are intentionally plain: for journal-grade typesetting,
paste an ``esttab`` RTF table or edit the OOXML afterwards.

Usage
-----
    python md2docx.py paper.md -o paper.docx
    python md2docx.py paper.md -o paper.docx --spec profile.json
    python md2docx.py paper.md -o paper.docx --base-docx 学校模板.docx --toc
    python md2docx.py paper.md -o paper.docx --title "论文题目"

Requires python-docx (``pip install python-docx``).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

try:
    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
except ImportError:
    print("[FAIL] 需要 python-docx：python -m pip install python-docx", file=sys.stderr)
    raise SystemExit(3)

CJK = re.compile(r"[\u4e00-\u9fff]")
INLINE = re.compile(r"(\*\*.+?\*\*|__.+?__|\*[^*\n]+?\*|`[^`\n]+?`|\$[^$\n]+?\$|"
                    r"\[[^\]\n]+\]\([^)]+\))")
TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$")
LIST_RE = re.compile(r"^\s*([-*+]|\d+[.)])\s+(.*)$")

DEFAULT = {
    "page": {"paper_cm": "21.0 x 29.7",
             "margin_上_cm": 2.54, "margin_下_cm": 2.54,
             "margin_左_cm": 3.17, "margin_右_cm": 3.17},
    "body": {"font_cn": "宋体", "font_en": "Times New Roman", "size_pt": 12,
             "line_spacing": 1.5, "first_indent_chars": 2, "align": "both"},
    "headings": {
        "1": {"font_cn": "黑体", "font_en": "Times New Roman", "size_pt": 16,
              "bold": True, "align": "center"},
        "2": {"font_cn": "黑体", "font_en": "Times New Roman", "size_pt": 14,
              "bold": True, "align": "left"},
        "3": {"font_cn": "黑体", "font_en": "Times New Roman", "size_pt": 12,
              "bold": True, "align": "left"},
    },
}


def merge_spec(spec):
    cfg = json.loads(json.dumps(DEFAULT))
    if not spec:
        return cfg
    if "profile" in spec:
        spec = spec["profile"]
    for section in ("page", "body", "headings"):
        if section not in spec:
            continue
        if section == "headings":
            for level, values in (spec.get("headings") or {}).items():
                cfg["headings"].setdefault(str(level), {}).update(values)
        else:
            cfg[section].update(spec[section] or {})
    return cfg


def apply_font(run, cn, en, size=None, bold=None, italic=None, color=None):
    run.font.name = en
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.append(rf)
    rf.set(qn("w:ascii"), en)
    rf.set(qn("w:hAnsi"), en)
    rf.set(qn("w:eastAsia"), cn)
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if italic is not None:
        run.font.italic = italic
    if color:
        run.font.color.rgb = RGBColor(*color)


def apply_line_spacing(paragraph_format, body):
    """Apply exact/atLeast point spacing or multiple spacing from a profile."""
    rule = body.get("line_spacing_rule") or "auto"
    if rule != "auto" and body.get("line_spacing_pt") is not None:
        paragraph_format.line_spacing = Pt(float(body["line_spacing_pt"]))
        paragraph_format.line_spacing_rule = (
            WD_LINE_SPACING.EXACTLY if rule == "exact" else WD_LINE_SPACING.AT_LEAST
        )
    else:
        paragraph_format.line_spacing = float(body.get("line_spacing") or 1.5)
        paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE


def split_doc_title(text: str):
    """Separate a leading document-level H1 from section headings.

    Papers commonly start with ``# 论文题目`` followed by ``## 摘要`` / ``## 一、引言``.
    Treating that H1 as a section would push every real chapter down one level
    and break template heading matching and TOC generation.  In this case the
    title is returned separately and later headings are shifted up by one.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    first_idx = next((i for i, l in enumerate(lines)
                      if re.match(r"^#\s+\S", l.strip())), None)
    if first_idx is not None and not any(
            re.match(r"^#{1,6}\s+\S", l.strip()) for l in lines[:first_idx]):
        after = lines[first_idx + 1:]
        if (any(re.match(r"^##\s+\S", l.strip()) for l in after)
                and not any(re.match(r"^#\s+\S", l.strip()) for l in after)):
            title = re.match(r"^#\s+(.*)$", lines[first_idx].strip()).group(1).strip()
            out = []
            for i, l in enumerate(lines):
                if i == first_idx:
                    out.append("")
                    continue
                m = re.match(r"^(#{2,6})\s+(.*)$", l.strip())
                out.append("#" * (len(m.group(1)) - 1) + " " + m.group(2) if m else l)
            return "\n".join(out), title
    # No H1 at all (cover supplies the title): shift H2+ up by one level.
    if (not any(re.match(r"^#\s+\S", l.strip()) for l in lines)
            and any(re.match(r"^##\s+\S", l.strip()) for l in lines)):
        out = []
        for l in lines:
            m = re.match(r"^(#{2,6})\s+(.*)$", l.strip())
            out.append("#" * (len(m.group(1)) - 1) + " " + m.group(2) if m else l)
        return "\n".join(out), None
    return text, None


def table_alignments(sep_line):
    """Return per-column alignment ('left'/'center'/'right') from a Markdown separator."""
    cells = [c.strip() for c in sep_line.strip().strip("|").split("|")]
    out = []
    for c in cells:
        if c.startswith(":") and c.endswith(":"):
            out.append("center")
        elif c.endswith(":"):
            out.append("right")
        else:
            out.append("left")
    return out


def first_line_chars(paragraph, chars, size_pt=12):
    ppr = paragraph._p.get_or_add_pPr()
    ind = ppr.find(qn("w:ind"))
    if ind is None:
        ind = OxmlElement("w:ind")
        ppr.append(ind)
    ind.set(qn("w:firstLineChars"), str(int(chars * 100)))
    ind.set(qn("w:firstLine"), str(int(chars * size_pt * 20)))


def set_three_line(table):
    tbl = table._tbl
    tblpr = tbl.tblPr
    old = tblpr.find(qn("w:tblBorders"))
    if old is not None:
        tblpr.remove(old)
    borders = OxmlElement("w:tblBorders")
    for edge, sz in (("top", 12), ("bottom", 12)):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(sz))
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "000000")
        borders.append(el)
    for edge in ("left", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        borders.append(el)
    tblpr.append(borders)
    _cell_border(table.rows[0].cells, "bottom", 6)


def _cell_border(cells, edge, sz):
    for cell in cells:
        tcpr = cell._tc.get_or_add_tcPr()
        old = tcpr.find(qn("w:tcBorders"))
        if old is not None:
            tcpr.remove(old)
        b = OxmlElement("w:tcBorders")
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(sz))
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "000000")
        b.append(el)
        tcpr.append(b)


def add_field(paragraph, instr, placeholder=""):
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    run._r.append(begin)
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = instr
    run._r.append(it)
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    run._r.append(sep)
    if placeholder:
        t = OxmlElement("w:t")
        t.text = placeholder
        run._r.append(t)
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(end)


class Converter:
    def __init__(self, md_path: Path, out_path: Path, spec=None,
                 base_docx=None, title=None, toc=False, page_numbers=True):
        self.md_path = md_path
        self.out_path = out_path
        self.cfg = merge_spec(spec)
        self.toc = toc
        self.page_numbers = page_numbers
        self.doc = Document(base_docx) if base_docx else Document()
        if base_docx:
            body = self.doc.element.body
            for child in list(body):
                if child.tag == qn("w:sectPr"):
                    continue
                body.remove(child)
        self._setup_page()
        self._setup_styles()
        self.in_references = False
        self.last_para = None
        self.has_title = bool(title)
        self.counts = {"headings": 0, "tables": 0, "images": 0, "paragraphs": 0}
        if title:
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(24)
            p.paragraph_format.space_after = Pt(12)
            r = p.add_run(title)
            apply_font(r, "黑体", "Times New Roman", 22, bold=True)
            self.counts["headings"] += 1
        if self.toc:
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run("目  录")
            apply_font(r, "黑体", "Times New Roman", 16, bold=True)
            add_field(self.doc.add_paragraph(), 'TOC \\o "1-3" \\h \\z \\u',
                      "右键更新目录（Word 会生成页码）")
            self.doc.add_page_break()

    def _setup_page(self):
        page = self.cfg.get("page") or {}
        sec = self.doc.sections[0]
        paper = str(page.get("paper_cm") or "21.0 x 29.7")
        m = re.match(r"([\d.]+)\s*x\s*([\d.]+)", paper)
        if m:
            w_, h_ = float(m.group(1)), float(m.group(2))
            if page.get("orientation") == "landscape" and h_ > w_:
                w_, h_ = h_, w_
            sec.page_width, sec.page_height = Cm(w_), Cm(h_)
        mapping = {"margin_上_cm": "top_margin", "margin_下_cm": "bottom_margin",
                   "margin_左_cm": "left_margin", "margin_右_cm": "right_margin",
                   "margin_页眉_cm": "header_distance", "margin_页脚_cm": "footer_distance",
                   "margin_装订线_cm": "gutter"}
        for key, attr in mapping.items():
            if page.get(key) is not None:
                try:
                    setattr(sec, attr, Cm(float(page[key])))
                except (AttributeError, ValueError):
                    pass
        if self.page_numbers:
            footer = sec.footer
            p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
            if "PAGE" not in p._p.xml:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                add_field(p, "PAGE", "1")

    def _setup_styles(self):
        styles = self.doc.styles
        body = self.cfg["body"]
        try:
            normal = styles["Normal"]
        except KeyError:
            # A bare template may not expose a style named "Normal" to
            # python-docx; explicit run formatting still applies.
            return
        normal.font.name = body["font_en"]
        normal.font.size = Pt(float(body["size_pt"]))
        rpr = normal.element.get_or_add_rPr()
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rpr.append(rf)
        rf.set(qn("w:ascii"), body["font_en"])
        rf.set(qn("w:hAnsi"), body["font_en"])
        rf.set(qn("w:eastAsia"), body["font_cn"])
        apply_line_spacing(normal.paragraph_format, body)
        for level, h in self.cfg["headings"].items():
            name = f"Heading {level}"
            try:
                st = styles[name]
            except KeyError:
                continue
            st.font.name = h.get("font_en", "Times New Roman")
            st.font.size = Pt(float(h.get("size_pt", 14)))
            st.font.bold = bool(h.get("bold", True))
            st.font.color.rgb = RGBColor(0, 0, 0)
            rpr = st.element.get_or_add_rPr()
            rf = rpr.find(qn("w:rFonts"))
            if rf is None:
                rf = OxmlElement("w:rFonts")
                rpr.append(rf)
            rf.set(qn("w:eastAsia"), h.get("font_cn", "黑体"))
            rf.set(qn("w:ascii"), h.get("font_en", "Times New Roman"))

    def _body_para(self, text="", indent=None):
        body = self.cfg["body"]
        p = self.doc.add_paragraph()
        pf = p.paragraph_format
        apply_line_spacing(pf, body)
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        p.alignment = {"both": WD_ALIGN_PARAGRAPH.JUSTIFY,
                       "left": WD_ALIGN_PARAGRAPH.LEFT,
                       "center": WD_ALIGN_PARAGRAPH.CENTER,
                       "right": WD_ALIGN_PARAGRAPH.RIGHT}.get(body.get("align", "both"),
                                                              WD_ALIGN_PARAGRAPH.JUSTIFY)
        if indent is None:
            indent = 0 if self.in_references else float(body.get("first_indent_chars", 2))
        if indent:
            first_line_chars(p, indent, float(body.get("size_pt", 12)))
        if self.in_references:
            pf.left_indent = Cm(0.74)
            pf.first_line_indent = Cm(-0.74)
        if text:
            self._inline(p, text)
        self.counts["paragraphs"] += 1
        self.last_para = p
        return p

    def _inline(self, paragraph, text):
        body = self.cfg["body"]
        for token in INLINE.split(text):
            if not token:
                continue
            bold = italic = mono = False
            content = token
            if token.startswith("**") and token.endswith("**") and len(token) > 4:
                bold, content = True, token[2:-2]
            elif token.startswith("__") and token.endswith("__") and len(token) > 4:
                bold, content = True, token[2:-2]
            elif token.startswith("`") and token.endswith("`") and len(token) > 2:
                mono, content = True, token[1:-1]
            elif token.startswith("*") and token.endswith("*") and len(token) > 2:
                italic, content = True, token[1:-1]
            elif token.startswith("$") and token.endswith("$") and len(token) > 2:
                content = token[1:-1]
                r = paragraph.add_run(content)
                apply_font(r, body["font_cn"], "Cambria Math",
                           float(body["size_pt"]), italic=False)
                continue
            elif token.startswith("[") and "](" in token and token.endswith(")"):
                label, url = token[1:-1].split("](", 1)
                r = paragraph.add_run(label)
                apply_font(r, body["font_cn"], body["font_en"], float(body["size_pt"]))
                continue
            r = paragraph.add_run(content)
            apply_font(r, "Consolas" if mono else body["font_cn"],
                       "Consolas" if mono else body["font_en"],
                       float(body["size_pt"]), bold=bold, italic=italic)

    def _heading(self, level, text):
        level = min(max(int(level), 1), 4)
        try:
            p = self.doc.add_heading(level=level)
        except KeyError:
            # Template has no built-in "Heading N" style (common in Chinese
            # school templates with custom style ids).  Use a normal paragraph
            # plus an explicit outline level so the TOC field still sees it.
            p = self.doc.add_paragraph()
            ppr = p._p.get_or_add_pPr()
            ol = OxmlElement("w:outlineLvl")
            ol.set(qn("w:val"), str(level - 1))
            ppr.append(ol)
        p.alignment = {"center": WD_ALIGN_PARAGRAPH.CENTER,
                       "left": WD_ALIGN_PARAGRAPH.LEFT,
                       "right": WD_ALIGN_PARAGRAPH.RIGHT,
                       "both": WD_ALIGN_PARAGRAPH.JUSTIFY}.get(
            self.cfg["headings"].get(str(level), {}).get("align", "left"),
            WD_ALIGN_PARAGRAPH.LEFT)
        p.paragraph_format.space_before = Pt(12 if level == 1 else 6)
        p.paragraph_format.space_after = Pt(6)
        r = p.add_run(text)
        h = self.cfg["headings"].get(str(level), {})
        apply_font(r, h.get("font_cn", "黑体"), h.get("font_en", "Times New Roman"),
                   float(h.get("size_pt", 14)), bold=bool(h.get("bold", True)),
                   color=(0, 0, 0))
        self.counts["headings"] += 1
        self.in_references = ("参考文献" in text) or ("References" in text)
        self.last_para = p
        return p

    def _caption(self, text, before=True):
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6 if before else 3)
        p.paragraph_format.space_after = Pt(3 if before else 6)
        r = p.add_run(text)
        apply_font(r, "宋体", "Times New Roman", 10.5, bold=True)
        self.last_para = p

    def _table(self, rows, aligns=None):
        if not rows:
            return
        # If the previous paragraph is a table caption, move it above the table.
        caption = None
        last = self.last_para.text.strip() if self.last_para is not None else ""
        if re.match(r"^表\s*(?:\d+[-—.]\d+|[A-Za-z]\b|\d+\b)", last) and len(last) < 60:
            caption = last
            self.last_para._p.getparent().remove(self.last_para._p)
        if caption:
            self._caption(caption, before=True)
        ncols = max(len(r) for r in rows)
        table = self.doc.add_table(rows=len(rows), cols=ncols)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = True
        aligns = aligns or []
        body = self.cfg["body"]
        align_map = {"left": WD_ALIGN_PARAGRAPH.LEFT,
                     "center": WD_ALIGN_PARAGRAPH.CENTER,
                     "right": WD_ALIGN_PARAGRAPH.RIGHT}
        for i, row in enumerate(rows):
            trpr = table.rows[i]._tr.get_or_add_trPr()
            cant = OxmlElement("w:cantSplit")
            trpr.append(cant)
            for j in range(ncols):
                cell = table.cell(i, j)
                cell.text = ""
                p = cell.paragraphs[0]
                if i == 0:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                else:
                    p.alignment = align_map.get(
                        aligns[j] if j < len(aligns) else "left", WD_ALIGN_PARAGRAPH.LEFT)
                text = row[j] if j < len(row) else ""
                r = p.add_run(text)
                apply_font(r, body.get("font_cn", "宋体"), body.get("font_en", "Times New Roman"),
                           10.5, bold=(i == 0))
        set_three_line(table)
        # Repeat the header row on page breaks.
        hdr = OxmlElement("w:tblHeader")
        hdr.set(qn("w:val"), "true")
        table.rows[0]._tr.get_or_add_trPr().append(hdr)
        self.counts["tables"] += 1
        self.last_para = None

    def _image(self, path, caption):
        target = Path(path)
        if not target.is_absolute():
            target = (self.md_path.parent / target).resolve()
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(3)
        if target.is_file():
            run = p.add_run()
            run.add_picture(str(target), width=Cm(14))
            self.counts["images"] += 1
        else:
            r = p.add_run(f"[缺图: {path}]")
            apply_font(r, "宋体", "Times New Roman", 10.5, italic=True)
        if caption:
            self._caption(caption, before=False)

    def _code_block(self, lines):
        for line in lines:
            p = self.doc.add_paragraph()
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(line if line else " ")
            apply_font(r, "宋体", "Consolas", 9)

    def convert(self, text: str):
        text, doc_title = split_doc_title(text)
        if doc_title and not self.has_title:
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(24)
            p.paragraph_format.space_after = Pt(12)
            r = p.add_run(doc_title)
            apply_font(r, "黑体", "Times New Roman", 22, bold=True)
            self.has_title = True
        lines = text.split("\n")
        buf, i = [], 0

        def flush():
            nonlocal buf
            if buf:
                para = "".join(buf) if all(CJK.search(x[-1:]) and CJK.search(x[:1]) for x in buf if x) \
                    else " ".join(buf)
                self._body_para(para)
                buf = []

        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            if stripped.startswith("```"):
                flush()
                lang = stripped[3:].strip()
                block = []
                i += 1
                while i < len(lines) and not lines[i].strip().startswith("```"):
                    block.append(lines[i])
                    i += 1
                self._code_block(block)
                i += 1
                continue
            if stripped.startswith("$$"):
                flush()
                if len(stripped) > 4 and stripped.endswith("$$"):
                    # 单行 $$...$$：直接取本行，不吞后续正文
                    math = stripped[2:-2]
                    i += 1
                else:
                    math = stripped.strip("$")
                    i += 1
                    while i < len(lines) and "$$" not in lines[i]:
                        math += " " + lines[i].strip()
                        i += 1
                    if i < len(lines):
                        math += " " + lines[i].strip().strip("$")
                        i += 1
                p = self.doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                r = p.add_run(math.strip())
                apply_font(r, "宋体", "Cambria Math", 12)
                self.last_para = p
                continue
            if not stripped:
                flush()
                i += 1
                continue
            m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
            if m:
                flush()
                self._heading(len(m.group(1)), m.group(2).strip())
                i += 1
                continue
            if stripped.startswith("|") and i + 1 < len(lines) and TABLE_SEP.match(lines[i + 1]):
                flush()
                rows = [self._split_row(stripped)]
                aligns = table_alignments(lines[i + 1])
                i += 2
                while i < len(lines) and lines[i].strip().startswith("|"):
                    rows.append(self._split_row(lines[i].strip()))
                    i += 1
                self._table(rows, aligns)
                continue
            img = re.match(r"^!\[(.*?)\]\((.*?)\)", stripped)
            if img:
                flush()
                self._image(img.group(2).strip(), img.group(1).strip())
                i += 1
                continue
            if stripped in ("<!-- pagebreak -->", "\\pagebreak", "\\newpage"):
                flush()
                self.doc.add_page_break()
                i += 1
                continue
            if stripped.startswith(">"):
                flush()
                p = self._body_para(stripped.lstrip("> ").strip())
                p.paragraph_format.left_indent = Cm(0.74)
                for run in p.runs:
                    run.font.italic = True
                i += 1
                continue
            lm = LIST_RE.match(line)
            if lm:
                flush()
                marker, content = lm.group(1), lm.group(2)
                style = "List Bullet" if not marker[0].isdigit() else "List Number"
                try:
                    p = self.doc.add_paragraph(style=style)
                except KeyError:
                    p = self.doc.add_paragraph()
                    content = ("• " if not marker[0].isdigit() else marker + " ") + content
                apply_line_spacing(p.paragraph_format, self.cfg["body"])
                self._inline(p, content)
                self.last_para = p
                i += 1
                continue
            if stripped.startswith("---") and set(stripped) <= {"-"}:
                flush()
                i += 1
                continue
            buf.append(stripped)
            i += 1
        flush()

    @staticmethod
    def _split_row(line):
        line = line.strip()
        if line.startswith("|"):
            line = line[1:]
        if line.endswith("|"):
            line = line[:-1]
        return [c.strip() for c in line.split("|")]

    def save(self):
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        # Ask Word to refresh TOC/page fields when the document is opened.
        if self.toc:
            settings = self.doc.settings.element
            upd = OxmlElement("w:updateFields")
            upd.set(qn("w:val"), "true")
            settings.append(upd)
        self.doc.save(self.out_path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Markdown 论文 -> 格式化 Word（三线表/中文字体/目录）")
    ap.add_argument("md")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--spec", help="extract_template_spec.py --profile 生成的 profile JSON")
    ap.add_argument("--base-docx", help="以学校模板为基础文档（保留页眉页脚与样式）")
    ap.add_argument("--title", help="在正文前加居中标题")
    ap.add_argument("--toc", action="store_true", help="插入目录域（打开 Word 后更新）")
    ap.add_argument("--no-page-numbers", action="store_true")
    args = ap.parse_args(argv)

    md_path = Path(args.md)
    if not md_path.is_file():
        print(f"[FAIL] 文件不存在: {md_path}", file=sys.stderr)
        return 2
    spec = {}
    if args.spec:
        try:
            spec = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[FAIL] spec 读取失败: {exc}", file=sys.stderr)
            return 2
    base = Path(args.base_docx) if args.base_docx else None
    if base and not base.is_file():
        print(f"[FAIL] 模板不存在: {base}", file=sys.stderr)
        return 2
    conv = Converter(md_path, Path(args.out), spec, base, args.title, args.toc,
                     not args.no_page_numbers)
    conv.convert(md_path.read_text(encoding="utf-8-sig"))
    conv.save()
    print(f"[OK] {args.out}")
    print(f"     标题 {conv.counts['headings']}，表格 {conv.counts['tables']}，"
          f"图片 {conv.counts['images']}，段落 {conv.counts['paragraphs']}")
    print("下一步: 打开 Word 更新目录/域；用 verify_numbers.py 做数值核验。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
