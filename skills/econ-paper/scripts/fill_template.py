#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fill a user-supplied Word template with a Markdown paper, preserving its layout.

Unlike ``md2docx.py --base-docx`` (which keeps styles but clears the body and
therefore loses the cover, declaration pages and TOC), this script keeps the
template document as-is and replaces only the content under its own headings:

    cover / declaration / TOC  -> kept untouched (TOC field stays updatable)
    摘要 / Abstract             -> replaced with the Markdown text
    body chapters               -> matched by heading text, content replaced
    参考文献 / 致谢              -> replaced
    trailing evaluation table   -> kept

Matching is generic: exact text, common aliases, fuzzy similarity, then order
for remaining body chapters.  A mapping report shows every decision so a wrong
match can be overridden with ``--map``.

Usage
-----
    python fill_template.py --template 学校模板.docx --md paper.md -o paper.docx
    python fill_template.py --template 学校模板.docx --md paper.md -o paper.docx \
        --meta meta.json --report mapping.md
    python fill_template.py --template 学校模板.docx --list

Requires python-docx.
"""
from __future__ import annotations

import argparse
import copy
import difflib
import json
import re
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
import md2docx as m2d  # noqa: E402
from extract_template_spec import (  # noqa: E402
    build_heading_map, dominant_body_style, parse_styles,
)

from docx import Document  # noqa: E402
from docx.enum.table import WD_TABLE_ALIGNMENT  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK  # noqa: E402
from docx.oxml import OxmlElement  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Cm, Pt  # noqa: E402

CJK = re.compile(r"[\u4e00-\u9fff]")
SPECIAL = {"摘要", "abstract", "参考文献", "references", "致谢", "附录", "acknowledgements"}
ALIASES = {
    "绪论": {"引言", "导论", "introduction"},
    "引言": {"绪论", "导论", "introduction"},
    "文献综述": {"文献回顾", "literature review"},
    "实证研究设计": {"研究设计", "research design"},
    "实证研究结果": {"实证结果", "结果分析", "实证分析"},
    "实证研究结论和对策建议": {"实证研究结果和对策建议", "结论与政策建议", "结论和建议"},
    "结论": {"结论与政策建议", "研究结论", "conclusion"},
    "参考文献": {"references"},
    "致谢": {"acknowledgements", "acknowledgments"},
}


@dataclass
class Block:
    kind: str                 # p / table / image / equation / pagebreak / list
    text: str = ""
    rows: list = field(default_factory=list)
    aligns: list = field(default_factory=list)
    path: str = ""
    caption: str = ""
    ordered: bool = False


@dataclass
class Section:
    level: int
    title: str
    blocks: list[Block] = field(default_factory=list)
    children: list["Section"] = field(default_factory=list)
    parent: "Section | None" = None
    style_id: str = ""
    heading_el: object = None
    content_els: list = field(default_factory=list)
    next_heading_el: object = None


# ---------------------------------------------------------------- markdown ---

def _join_lines(lines):
    out = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if out and CJK.search(out[-1:]) and CJK.search(line[:1]):
            out += line
        else:
            out += (" " if out else "") + line
    return out


def parse_markdown(text: str) -> Section:
    text, _ = m2d.split_doc_title(text)
    root = Section(0, "")
    stack = [root]
    lines = text.split("\n")
    buf = []
    i = 0

    def flush():
        nonlocal buf
        if buf:
            stack[-1].blocks.append(Block("p", _join_lines(buf)))
            buf = []

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            flush()
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                stack[-1].blocks.append(Block("p", lines[i]))
                i += 1
            i += 1
            continue
        if stripped.startswith("$$"):
            flush()
            if len(stripped) > 4 and stripped.endswith("$$"):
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
            stack[-1].blocks.append(Block("equation", math.strip()))
            continue
        h = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if h:
            flush()
            level = len(h.group(1))
            while stack and stack[-1].level >= level:
                stack.pop()
            parent = stack[-1] if stack else root
            sec = Section(level, h.group(2).strip(), parent=parent)
            parent.children.append(sec)
            stack.append(sec)
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and m2d.TABLE_SEP.match(lines[i + 1]):
            flush()
            rows = [_split_row(stripped)]
            aligns = m2d.table_alignments(lines[i + 1])
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_split_row(lines[i].strip()))
                i += 1
            stack[-1].blocks.append(Block("table", rows=rows, aligns=aligns))
            continue
        img = re.match(r"^!\[(.*?)\]\((.*?)\)", stripped)
        if img:
            flush()
            stack[-1].blocks.append(Block("image", path=img.group(2).strip(),
                                          caption=img.group(1).strip()))
            i += 1
            continue
        if stripped in ("<!-- pagebreak -->", "\\pagebreak", "\\newpage"):
            flush()
            stack[-1].blocks.append(Block("pagebreak"))
            i += 1
            continue
        lm = m2d.LIST_RE.match(line)
        if lm:
            flush()
            stack[-1].blocks.append(Block("list", text=lm.group(2).strip(),
                                          ordered=lm.group(1)[0].isdigit()))
            i += 1
            continue
        if stripped.startswith(">"):
            flush()
            stack[-1].blocks.append(Block("p", stripped.lstrip("> ").strip()))
            i += 1
            continue
        if not stripped:
            flush()
            i += 1
            continue
        if stripped.startswith("---") and set(stripped) <= {"-"}:
            flush()
            i += 1
            continue
        buf.append(stripped)
        i += 1
    flush()
    return root


def _split_row(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


# ----------------------------------------------------------------- template ---

def _text_of(el):
    return "".join(t.text or "" for t in el.iter(qn("w:t")))


def parse_template(doc: Document, z: zipfile.ZipFile):
    hmap = build_heading_map(z)
    body = doc.element.body
    children = list(body)

    headings = []
    for i, el in enumerate(children):
        if el.tag != qn("w:p"):
            continue
        ppr = el.find(qn("w:pPr"))
        if ppr is None:
            continue
        st = ppr.find(qn("w:pStyle"))
        if st is None:
            continue
        sid = st.get(qn("w:val"))
        lvl = hmap.get(sid)
        text = _text_of(el).strip()
        if lvl and text and not _is_toc(el):
            headings.append((i, lvl, text, sid, el))

    # Fallback for templates that rely on direct formatting rather than
    # heading styles: recognize common Chinese section headings by text.
    if not headings:
        for i, el in enumerate(children):
            if el.tag != qn("w:p"):
                continue
            text = _text_of(el).strip()
            lvl = _guess_level(text)
            if lvl:
                headings.append((i, lvl, text, "", el))

    # Stop at the first section break after the last heading, so trailing
    # material (e.g. the school's evaluation table) is preserved untouched.
    end_idx = len(children)
    if headings:
        last_heading_idx = headings[-1][0]
        for i in range(last_heading_idx + 1, len(children)):
            el = children[i]
            if el.tag == qn("w:sectPr"):
                end_idx = i
                break
            if el.tag == qn("w:p") and el.find(".//" + qn("w:sectPr")) is not None:
                end_idx = i
                break
    toc_start = _find_toc_start(children, end_idx, hmap)

    # Start at 摘要/Abstract, else the first H1 after the last TOC paragraph.
    start_pos = 0
    for idx, (i, lvl, text, sid, el) in enumerate(headings):
        if lvl == 1 and _norm(text) in ("摘要", "abstract"):
            start_pos = idx
            break
    else:
        last_toc = max((i for i, el in enumerate(children[:end_idx])
                        if el.tag == qn("w:p") and _style_id(el) in ("7", "8")), default=-1)
        for idx, (i, lvl, text, sid, el) in enumerate(headings):
            if lvl == 1 and i > last_toc:
                start_pos = idx
                break

    sections = []
    for idx in range(start_pos, len(headings)):
        i, lvl, text, sid, el = headings[idx]
        nxt = headings[idx + 1][4] if idx + 1 < len(headings) else None
        end = headings[idx + 1][0] if idx + 1 < len(headings) else end_idx
        # The TOC sits between Abstract and the first body chapter; it is not a
        # heading, so stop the Abstract content before it and keep the TOC block.
        if toc_start is not None and i < toc_start < end:
            end = toc_start
            nxt = children[toc_start]
        content = [c for c in children[i + 1:end]]
        sec = Section(lvl, text, style_id=sid, heading_el=el,
                      content_els=content, next_heading_el=nxt)
        sections.append(sec)

    root = Section(0, "")
    stack = [root]
    for sec in sections:
        while stack and stack[-1].level >= sec.level:
            stack.pop()
        parent = stack[-1] if stack else root
        sec.parent = parent
        parent.children.append(sec)
        stack.append(sec)
    return root, len(sections), end_idx


def _style_id(el):
    ppr = el.find(qn("w:pPr"))
    if ppr is None:
        return ""
    st = ppr.find(qn("w:pStyle"))
    return st.get(qn("w:val")) if st is not None else ""


def _is_toc(el):
    xml = el.xml if hasattr(el, "xml") else ""
    return "PAGEREF" in xml or _style_id(el) in ("7", "8")


def _guess_level(text: str) -> int:
    t = (text or "").strip()
    if not t:
        return 0
    if t in ("摘要", "Abstract", "绪论", "引言", "结论", "参考文献", "致谢", "附录"):
        return 1
    if re.match(r"^[一二三四五六七八九十百]+、", t):
        return 1
    if re.match(r"^第[一二三四五六七八九十百]+[章节]", t):
        return 1
    if re.match(r"^[（(][一二三四五六七八九十百]+[）)]", t):
        return 2
    if re.match(r"^\d+[.、．]\s*\S", t) and len(t) < 40:
        return 3
    return 0


def _find_toc_start(children, end_idx, hmap):
    """Index of the '目录' paragraph or the first TOC-field paragraph."""
    for i, el in enumerate(children[:end_idx]):
        if el.tag != qn("w:p"):
            continue
        text = _text_of(el).strip()
        sid = _style_id(el)
        if sid in hmap:
            continue
        if text in ("目录", "目 录", "目  录"):
            return i
        if "TOC \\o" in el.xml or "TOC \\" in el.xml:
            return i
        if sid in ("7", "8"):
            return i
    return None


def _norm(s: str) -> str:
    s = (s or "").strip().lower()
    s = re.sub(r"^[一二三四五六七八九十百]+[、.．]\s*", "", s)
    s = re.sub(r"^[（(][一二三四五六七八九十百]+[）)]\s*", "", s)
    s = re.sub(r"^\d+(?:\.\d+)*[、.．]?\s*", "", s)
    s = re.sub(r"^第[一二三四五六七八九十百]+[章节]\s*", "", s)
    s = re.sub(r"[\s\-—_:：、，,。.．；;！!？?（）()\[\]【】《》<>“”\"']", "", s)
    return s


def _walk(sec):
    yield sec
    for ch in sec.children:
        yield from _walk(ch)


def _same_family(a: str, b: str) -> bool:
    na, nb = _norm(a), _norm(b)
    if na == nb:
        return True
    if nb in ALIASES.get(na, set()) or na in ALIASES.get(nb, set()):
        return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= 0.55


def match_tree(tpl_root, md_root, mapping_override=None):
    """Return (pairs, unmatched_tpl, unmatched_md); pairs are (tpl, md)."""
    override = {(k or "").strip(): (v or "").strip()
                for k, v in (mapping_override or {}).items()}
    pairs, used_md = [], set()
    unmatched_tpl, unmatched_md = [], []

    def match_level(tpl_parent, md_parent, allow_order=True):
        tpl_children = [s for s in tpl_parent.children]
        md_children = [s for s in md_parent.children]
        # 1) explicit override, 2) exact/alias/fuzzy
        for tsec in tpl_children:
            target = override.get(tsec.title)
            chosen = None
            if target:
                chosen = next((m for m in md_children if m.title.strip() == target), None)
            if chosen is None:
                special = _norm(tsec.title) in SPECIAL
                for m in md_children:
                    if id(m) in used_md:
                        continue
                    if special or _norm(m.title) in SPECIAL:
                        # Never fuzzy-match 摘要/Abstract/参考文献/致谢; only
                        # exact text or an explicit alias.
                        if _norm(tsec.title) == _norm(m.title):
                            chosen = m
                            break
                        continue
                    if _same_family(tsec.title, m.title):
                        chosen = m
                        break
            if chosen is not None and id(chosen) not in used_md:
                pairs.append((tsec, chosen))
                used_md.add(id(chosen))
                match_level(tsec, chosen, allow_order)
            else:
                unmatched_tpl.append(tsec)
        # 3) order-match remaining non-special body sections
        remaining_t = [s for s in tpl_children if not any(s is p[0] for p in pairs)
                       and _norm(s.title) not in SPECIAL]
        remaining_m = [s for s in md_children if id(s) not in used_md
                       and _norm(s.title) not in SPECIAL]
        if allow_order:
            same_count = len(remaining_t) == len(remaining_m)
            for tsec, msec in zip(remaining_t, remaining_m):
                # Only fall back to positional matching when the two remaining
                # chains have the same length or at least share some wording;
                # otherwise an unrelated extra chapter would silently steal a
                # template section.
                if not same_count and difflib.SequenceMatcher(
                        None, _norm(tsec.title), _norm(msec.title)).ratio() < 0.2:
                    continue
                pairs.append((tsec, msec))
                used_md.add(id(msec))
                match_level(tsec, msec, allow_order)
        for m in md_children:
            if id(m) not in used_md:
                unmatched_md.append(m)

    match_level(tpl_root, md_root, True)
    matched_t = {id(t) for t, _ in pairs}
    unmatched_tpl = [t for t in unmatched_tpl if id(t) not in matched_t]
    return pairs, unmatched_tpl, unmatched_md


# ------------------------------------------------------------------ filler ---

class Filler:
    def __init__(self, doc: Document, profile: dict, body_style_id: str = "1",
                 ref_style_name: str | None = None, md_dir: Path | None = None):
        self.doc = doc
        self.body = doc.element.body
        self.profile = profile
        self.md_dir = md_dir
        self.body_cfg = profile.get("body", {})
        self.body_style_name = "Normal"
        for st in doc.styles:
            if getattr(st, "style_id", None) == body_style_id:
                self.body_style_name = st.name
                break
        try:
            self.body_style = doc.styles[self.body_style_name]
        except KeyError:
            self.body_style = None
        self.ref_style_name = ref_style_name
        self.cfg = {"body": self.body_cfg, "headings": profile.get("headings", {})}
        self.counts = {"sections": 0, "paragraphs": 0, "tables": 0, "images": 0}

    def _insert_before(self, el, anchor):
        if anchor is not None:
            anchor.addprevious(el)
        else:
            sect = self.body.find(qn("w:sectPr"))
            if sect is not None:
                self.body.insert(self.body.index(sect), el)
            else:
                self.body.append(el)

    def _new_p(self, text="", bold=False, italic=False, indent=None, align=None,
               size=None, style_name=None, hanging=False):
        p = self.doc.add_paragraph()
        chosen = style_name or self.body_style_name
        try:
            p.style = self.doc.styles[chosen]
        except KeyError:
            if self.body_style is not None:
                p.style = self.body_style
        body = self.body_cfg
        pf = p.paragraph_format
        m2d.apply_line_spacing(pf, body)
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        p.alignment = {"both": WD_ALIGN_PARAGRAPH.JUSTIFY,
                       "left": WD_ALIGN_PARAGRAPH.LEFT,
                       "center": WD_ALIGN_PARAGRAPH.CENTER,
                       "right": WD_ALIGN_PARAGRAPH.RIGHT}.get(
            align or body.get("align", "both"), WD_ALIGN_PARAGRAPH.JUSTIFY)
        chars = body.get("first_indent_chars", 2) if indent is None else indent
        if hanging:
            pf.left_indent = Cm(0.74)
            pf.first_line_indent = Cm(-0.74)
        elif chars:
            m2d.first_line_chars(p, float(chars), float(body.get("size_pt", 12)))
        if text:
            for token in m2d.INLINE.split(text):
                if not token:
                    continue
                b, it, mono, content = bold, italic, False, token
                if token.startswith("**") and token.endswith("**") and len(token) > 4:
                    b, content = True, token[2:-2]
                elif token.startswith("`") and token.endswith("`") and len(token) > 2:
                    mono, content = True, token[1:-1]
                elif token.startswith("*") and token.endswith("*") and len(token) > 2:
                    it, content = True, token[1:-1]
                r = p.add_run(content)
                m2d.apply_font(r, "Consolas" if mono else body.get("font_cn", "宋体"),
                               "Consolas" if mono else body.get("font_en", "Times New Roman"),
                               size or float(body.get("size_pt", 12)), bold=b, italic=it)
        self.counts["paragraphs"] += 1
        return p

    def _caption(self, text, before=True):
        p = self._new_p(text, bold=True, indent=0, align="center", size=10.5)
        p.paragraph_format.space_before = Pt(6 if before else 3)
        p.paragraph_format.space_after = Pt(3 if before else 6)
        return p

    def _table(self, rows, anchor, aligns=None):
        ncols = max(len(r) for r in rows)
        table = self.doc.add_table(rows=len(rows), cols=ncols)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = True
        aligns = aligns or []
        body = self.body_cfg
        align_map = {"left": WD_ALIGN_PARAGRAPH.LEFT,
                     "center": WD_ALIGN_PARAGRAPH.CENTER,
                     "right": WD_ALIGN_PARAGRAPH.RIGHT}
        for i, row in enumerate(rows):
            trpr = table.rows[i]._tr.get_or_add_trPr()
            trpr.append(OxmlElement("w:cantSplit"))
            for j in range(ncols):
                cell = table.cell(i, j)
                cell.text = ""
                p = cell.paragraphs[0]
                if i == 0:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                else:
                    p.alignment = align_map.get(
                        aligns[j] if j < len(aligns) else "left", WD_ALIGN_PARAGRAPH.LEFT)
                r = p.add_run(row[j] if j < len(row) else "")
                m2d.apply_font(r, body.get("font_cn", "宋体"),
                               body.get("font_en", "Times New Roman"),
                               10.5, bold=(i == 0))
        m2d.set_three_line(table)
        hdr = OxmlElement("w:tblHeader")
        hdr.set(qn("w:val"), "true")
        table.rows[0]._tr.get_or_add_trPr().append(hdr)
        self.counts["tables"] += 1
        self._insert_before(table._tbl, anchor)

    def _image(self, path, caption, anchor):
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        target = Path(path)
        if not target.is_absolute():
            base = self.md_dir if self.md_dir is not None else Path.cwd()
            target = (base / target).resolve()
        if target.is_file():
            p.add_run().add_picture(str(target), width=Cm(14))
            self.counts["images"] += 1
        else:
            r = p.add_run(f"[缺图: {path}]")
            m2d.apply_font(r, "宋体", "Times New Roman", 10.5, italic=True)
        self._insert_before(p._p, anchor)
        if caption:
            c = self._caption(caption, before=False)
            self._insert_before(c._p, anchor)

    def render_blocks(self, blocks, anchor, ref_mode=False):
        for idx, b in enumerate(blocks):
            if b.kind == "p":
                is_kw = bool(re.match(r"^\**\s*(关键词|关键字|keywords?)\**\s*[：:]",
                                      b.text, re.I))
                is_cap = (bool(re.match(r"^表\s*(?:\d+[-—.]\d+|[A-Za-z]\b|\d+\b)",
                                        b.text.strip()))
                          and len(b.text.strip()) < 60
                          and idx + 1 < len(blocks) and blocks[idx + 1].kind == "table")
                if is_cap:
                    p = self._caption(b.text)
                else:
                    p = self._new_p(
                        b.text,
                        style_name=self.ref_style_name if ref_mode else None,
                        hanging=ref_mode,
                        indent=0 if (ref_mode or is_kw) else None)
                self._insert_before(p._p, anchor)
            elif b.kind == "list":
                prefix = "" if b.ordered else "• "
                p = self._new_p(prefix + b.text, indent=0)
                p.paragraph_format.left_indent = Cm(0.74)
                self._insert_before(p._p, anchor)
            elif b.kind == "equation":
                p = self._new_p(b.text, indent=0, align="center")
                for r in p.runs:
                    m2d.apply_font(r, "宋体", "Cambria Math", float(self.body_cfg.get("size_pt", 12)))
                self._insert_before(p._p, anchor)
            elif b.kind == "table":
                self._table(b.rows, anchor, b.aligns)
            elif b.kind == "image":
                self._image(b.path, b.caption, anchor)
            elif b.kind == "pagebreak":
                p = self.doc.add_paragraph()
                p.add_run().add_break(WD_BREAK.PAGE)
                self._insert_before(p._p, anchor)
            elif b.kind == "control":
                el = b.rows[0] if b.rows else None
                if b.text == "sect" and el is not None:
                    self._insert_before(el, anchor)
                else:
                    p = self.doc.add_paragraph()
                    p.add_run().add_break(WD_BREAK.PAGE)
                    self._insert_before(p._p, anchor)

    def fill_section(self, tsec: Section, msec: Section | None):
        anchor = tsec.next_heading_el
        controls = []   # (position, "sect"/"page", element)
        for pos, el in enumerate(tsec.content_els):
            if el.tag == qn("w:p") and el.find(".//" + qn("w:sectPr")) is not None:
                controls.append((pos, "sect", el))
                continue
            if el.tag == qn("w:p"):
                br = el.find(".//" + qn("w:br"))
                if br is not None and br.get(qn("w:type")) == "page":
                    # The page-break paragraph may still carry sample text;
                    # preserve the break, not the text.
                    controls.append((pos, "page", None))
                    continue
        for el in list(tsec.content_els):
            try:
                self.body.remove(el)
            except ValueError:
                pass
        ref_mode = _norm(tsec.title) in ("参考文献", "references")
        blocks = list(msec.blocks) if msec is not None else []
        if controls:
            # Keep section/page breaks near their original relative position
            # instead of stacking all of them at the end of the section.
            total = max(len(tsec.content_els), 1)
            merged = [(int(round(pos / total * len(blocks))),
                       Block("control", text=kind, rows=[el] if el is not None else []))
                      for pos, kind, el in controls]
            merged += [(idx, b) for idx, b in enumerate(blocks)]
            merged.sort(key=lambda x: x[0])
            blocks = [b for _, b in merged]
        self.render_blocks(blocks, anchor, ref_mode=ref_mode)
        self.counts["sections"] += 1

    def replace_heading_text(self, tsec: Section, title: str):
        p = tsec.heading_el
        for r in list(p.findall(qn("w:r"))):
            p.remove(r)
        r = OxmlElement("w:r")
        t = OxmlElement("w:t")
        t.set(qn("xml:space"), "preserve")
        t.text = title
        r.append(t)
        p.append(r)


def fill_cover(doc: Document, meta: dict):
    """Best-effort cover fill, keyed by style names and a two-column table."""
    changed = []
    for i, p in enumerate(doc.paragraphs[:30]):
        name = (p.style.name or "").lower()
        text = p.text.strip()
        val = None
        if "封面中文标题" in name:
            val = meta.get("title")
        elif "封面英文标题" in name:
            val = meta.get("title_en")
        elif "封面日期" in name:
            val = meta.get("date")
        elif i < 12 and re.match(r"^The Subject of Thesis", text, re.I):
            val = meta.get("title_en")
        if val:
            if p.runs:
                p.runs[0].text = val
                for r in p.runs[1:]:
                    r.text = ""
            else:
                p.add_run(val)
            changed.append(("paragraph", text[:20], val))
    # Cover info table: label in the first cell, value in the second.
    labels = {
        "学院": meta.get("college"), "专业": meta.get("major"),
        "班级": meta.get("class"), "学生姓名": meta.get("author"),
        "学号": meta.get("student_id"), "指导教师": meta.get("advisor"),
    }
    for table in doc.tables[:2]:
        for row in table.rows:
            cells = row.cells
            if len(cells) < 2:
                continue
            label = re.sub(r"[\s：:]", "", cells[0].text)
            for key, val in labels.items():
                if val and key in label:
                    cell = cells[1]
                    p = cell.paragraphs[0]
                    if p.runs:
                        p.runs[0].text = val
                        for r in p.runs[1:]:
                            r.text = ""
                    else:
                        p.add_run(val)
                    changed.append(("cell", label, val))
    return changed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="按用户提供的 Word 模板填充 Markdown 论文")
    ap.add_argument("--template", required=True)
    ap.add_argument("--md", help="Markdown 论文")
    ap.add_argument("-o", "--out", help="输出 docx")
    ap.add_argument("--spec", help="extract_template_spec.py --profile 生成的 profile JSON")
    ap.add_argument("--meta", help="封面信息 JSON")
    ap.add_argument("--map", help="标题映射 JSON：{模板标题: Markdown 标题}")
    ap.add_argument("--replace-headings", action="store_true",
                    help="用 Markdown 标题替换模板标题文字（保留样式）")
    ap.add_argument("--append-extra", action="store_true",
                    help="把未匹配的 Markdown 章节追加到正文末尾")
    ap.add_argument("--report", help="映射报告 Markdown")
    ap.add_argument("--list", action="store_true", help="只列出模板标题结构")
    ap.add_argument("--clean-notes", action="store_true",
                    help="删除模板封面/正文中以“注：”开头的说明文字")
    ap.add_argument("--dry-run", action="store_true", help="只输出映射，不写 docx")
    args = ap.parse_args(argv)

    tpl_path = Path(args.template)
    if not tpl_path.is_file():
        print(f"[FAIL] 模板不存在: {tpl_path}", file=sys.stderr)
        return 2
    z = zipfile.ZipFile(tpl_path)
    doc = Document(tpl_path)
    profile = {}
    body_style_id = "1"
    if args.spec:
        spec_data = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
        body_style_id = spec_data.get("body_style_id") or "1"
        profile = spec_data.get("profile", spec_data)
    if not profile:
        page = {}
        styles = parse_styles(z)
        body_id = dominant_body_style(z, build_heading_map(z))
        body_style_id = body_id or "1"
        from extract_template_spec import build_profile, parse_page
        page = parse_page(z)
        profile = build_profile(page, styles, [], body_id)

    tpl_root, n_sections, end_idx = parse_template(doc, z)
    # Use the template's own reference paragraph style (often a hanging-indent
    # List Paragraph) for the new bibliography entries.
    ref_style_name = None
    id_to_name = {getattr(st, "style_id", None): st.name for st in doc.styles}
    for sec in _walk(tpl_root):
        if _norm(sec.title) in ("参考文献", "references"):
            for el in sec.content_els:
                if el.tag == qn("w:p"):
                    sid = _style_id(el)
                    if sid and sid in id_to_name:
                        ref_style_name = id_to_name[sid]
                        break
            break
    if args.list:
        def show(sec, depth=0):
            print("  " * depth + f"H{sec.level} {sec.title}  (style {sec.style_id})")
            for ch in sec.children:
                show(ch, depth + 1)
        for ch in tpl_root.children:
            show(ch)
        print(f"\n共 {n_sections} 个标题")
        return 0
    if not args.md or not args.out:
        ap.error("需要 --md 与 -o（除非 --list）")

    md_root = parse_markdown(Path(args.md).read_text(encoding="utf-8-sig"))
    override = {}
    if args.map:
        override = json.loads(Path(args.map).read_text(encoding="utf-8-sig"))
    pairs, unmatched_tpl, unmatched_md = match_tree(tpl_root, md_root, override)

    filler = Filler(doc, profile, body_style_id=body_style_id,
                    ref_style_name=ref_style_name,
                    md_dir=Path(args.md).parent.resolve())
    for tsec, msec in pairs:
        filler.fill_section(tsec, msec)
        if args.replace_headings:
            filler.replace_heading_text(tsec, msec.title)
    for tsec in unmatched_tpl:
        filler.fill_section(tsec, None)

    cover_changes = []
    if args.meta:
        meta = json.loads(Path(args.meta).read_text(encoding="utf-8-sig"))
        cover_changes = fill_cover(doc, meta)
    if args.clean_notes:
        note_hints = ("此处", "阅后删除", "请填写", "填写", "示例", "模板", "删除")
        for p in list(doc.paragraphs) + [p for t in doc.tables
                                         for row in t.rows for c in row.cells
                                         for p in c.paragraphs]:
            text = p.text.strip()
            if text.startswith(("注：", "注:")) and any(h in text for h in note_hints):
                try:
                    p._p.getparent().remove(p._p)
                except Exception:
                    pass

    if args.append_extra:
        # Append unmatched top-level Markdown sections before the final sectPr.
        for msec in [m for m in unmatched_md if m.level == 1]:
            anchor = None
            body = doc.element.body
            sect = body.find(qn("w:sectPr"))
            if sect is not None:
                anchor = sect
            h = doc.add_paragraph()
            try:
                h.style = doc.styles[f"Heading {msec.level}"]
            except KeyError:
                h.style = doc.styles["Normal"]
            h.add_run(msec.title)
            filler._insert_before(h._p, anchor)
            filler.render_blocks(msec.blocks, anchor)
            for ch in msec.children:
                h2 = doc.add_paragraph()
                try:
                    h2.style = doc.styles[f"Heading {ch.level}"]
                except KeyError:
                    h2.style = doc.styles["Normal"]
                h2.add_run(ch.title)
                filler._insert_before(h2._p, anchor)
                filler.render_blocks(ch.blocks, anchor)

    # Ask Word to refresh the TOC when the document opens.
    try:
        settings = doc.settings.element
        upd = OxmlElement("w:updateFields")
        upd.set(qn("w:val"), "true")
        settings.append(upd)
    except Exception:
        pass

    if not args.dry_run:
        doc.save(args.out)

    lines = ["# 模板填充映射", "",
             f"- 模板：`{tpl_path}`",
             f"- Markdown：`{args.md}`",
             f"- 模板标题数：{n_sections}；已匹配：{len(pairs)}；"
             f"未匹配模板：{len(unmatched_tpl)}；未匹配 Markdown：{len(unmatched_md)}"]
    if cover_changes:
        lines.append(f"- 封面字段：{len(cover_changes)} 处")
    lines += ["", "| 模板标题 | Markdown 标题 | 方式 |", "|---|---|---|"]
    md_titles = {id(m): m.title for _, m in pairs}
    for tsec, msec in pairs:
        lines.append(f"| {tsec.title} | {msec.title} | matched |")
    for tsec in unmatched_tpl:
        lines.append(f"| {tsec.title} | （空） | 未匹配，已清空示例内容 |")
    for msec in unmatched_md:
        lines.append(f"| （无） | {msec.title} | 未匹配 |")
    report = "\n".join(lines) + "\n"
    if args.report:
        Path(args.report).write_text(report, encoding="utf-8")

    print(f"模板标题 {n_sections}；匹配 {len(pairs)}；"
          f"未匹配模板 {len(unmatched_tpl)}；未匹配 Markdown {len(unmatched_md)}")
    for tsec, msec in pairs:
        print(f"  {tsec.title}  <-  {msec.title}")
    for tsec in unmatched_tpl:
        print(f"  [空] {tsec.title}")
    if unmatched_md:
        print("  未匹配 Markdown：" + "；".join(m.title for m in unmatched_md))
    if args.report:
        print(f"报告: {args.report}")
    if args.dry_run:
        print("[dry-run] 未写 docx")
    else:
        print(f"[OK] {args.out}")
        print(f"     段落 {filler.counts['paragraphs']}，表格 {filler.counts['tables']}，"
              f"图片 {filler.counts['images']}")
        print("提示: 打开 Word 后更新目录域；封面信息若未填，用 --meta 或手工填写。")
    return 1 if unmatched_md else 0


if __name__ == "__main__":
    sys.exit(main())
