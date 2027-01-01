#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extract a Word template's real layout spec (page, styles, headings, tables).

Why not "just copy the template": Chinese university templates mix built-in
heading styles, custom styles based on them, direct formatting, TOC fields and
text boxes.  This script reads the stylesheet and document XML to produce a
portable JSON profile that ``md2docx.py`` can apply.

Usage
-----
    python extract_template_spec.py 学校模板.docx
    python extract_template_spec.py 学校模板.docx --json spec.json
    python extract_template_spec.py 学校模板.docx --profile profile.json

Outputs a ``profile`` block ready for ``md2docx.py --spec``::

    {"page": {...}, "body": {...}, "headings": {"1": {...}, "2": {...}}}
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, OrderedDict
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
PT_TO_HAO = OrderedDict([
    (42, "初号"), (36, "小初"), (26, "一号"), (24, "小一"),
    (22, "二号"), (18, "小二"), (16, "三号"), (15, "小三"),
    (14, "四号"), (12, "小四"), (10.5, "五号"), (9, "小五"),
    (7.5, "六号"), (6.5, "小六"),
])


def hao(pt):
    if pt is None:
        return None
    for k, v in PT_TO_HAO.items():
        if abs(k - pt) < 0.3:
            return v
    return f"{pt}pt"


def twip_cm(v):
    """twip -> cm. 1 twip = 1/20 pt; A4 width 11906 twips = 21.0 cm."""
    if v is None:
        return None
    return round(int(v) * 2.54 / 1440, 2)


def text_of(el):
    return "".join(t.text or "" for t in el.iter(W + "t"))


def has_toc_pagenum(p):
    """True for a TOC entry, not a real heading.

    A real heading may carry a ``_Toc`` bookmark (Word inserts one for every
    heading), so ``_Toc`` must not be used as the test.  Use a PAGEREF field or
    a tab followed by a page number instead.
    """
    xml = ET.tostring(p, encoding="unicode")
    if "PAGEREF" in xml:
        return True
    return p.find(".//" + W + "tab") is not None and \
        bool(re.search(r"\d{1,4}$", text_of(p).strip()))


def parse_styles(z):
    try:
        root = ET.fromstring(z.read("word/styles.xml"))
    except KeyError:
        return []
    out = []
    for st in root.findall(W + "style"):
        sid = st.get(W + "styleId")
        nm_el = st.find(W + "name")
        name = nm_el.get(W + "val") if nm_el is not None else sid
        rpr, ppr = st.find(W + "rPr"), st.find(W + "pPr")
        based = st.find(W + "basedOn")
        spec = {"styleId": sid, "name": name, "type": st.get(W + "type"),
                "based_on": based.get(W + "val") if based is not None else None}
        if rpr is not None:
            rf = rpr.find(W + "rFonts")
            if rf is not None:
                spec["ascii_font"] = rf.get(W + "ascii")
                spec["eastAsia_font"] = rf.get(W + "eastAsia")
            sz = rpr.find(W + "sz")
            if sz is not None:
                try:
                    pt = int(sz.get(W + "val")) / 2
                    spec["size_pt"] = pt
                    spec["size_hao"] = hao(pt)
                except (TypeError, ValueError):
                    pass
            spec["bold"] = bool(
                rpr.find(W + "b") is not None
                and (rpr.find(W + "b").get(W + "val") or "1").lower()
                not in ("0", "false", "off"))
        if ppr is not None:
            jc = ppr.find(W + "jc")
            if jc is not None:
                spec["align"] = jc.get(W + "val")
            sp = ppr.find(W + "spacing")
            if sp is not None:
                ln, rule = sp.get(W + "line"), sp.get(W + "lineRule") or "auto"
                if ln:
                    try:
                        if rule == "auto":
                            # 240 twip = 1 倍行距
                            spec["line_spacing"] = round(int(ln) / 240, 2)
                        else:
                            # exact/atLeast 的 w:line 是 twip：20 twip = 1pt
                            spec["line_spacing_pt"] = round(int(ln) / 20, 2)
                    except (TypeError, ValueError):
                        pass
                    spec["line_rule"] = rule
            ind = ppr.find(W + "ind")
            if ind is not None:
                fc = ind.get(W + "firstLineChars")
                if fc:
                    spec["first_indent_chars"] = int(fc) / 100
                fl = ind.get(W + "firstLine")
                if fl and not fc:
                    spec["first_indent_cm"] = twip_cm(fl)
        out.append(spec)
    return out


def _parse_sect_page(sect):
    pg = {}
    m = sect.find(W + "pgMar")
    if m is not None:
        for k, label in (("top", "上"), ("bottom", "下"), ("left", "左"), ("right", "右"),
                         ("header", "页眉"), ("footer", "页脚"), ("gutter", "装订线")):
            v = m.get(W + k)
            if v:
                pg[f"margin_{label}_cm"] = twip_cm(v)
    s = sect.find(W + "pgSz")
    if s is not None:
        w_, h_ = s.get(W + "w"), s.get(W + "h")
        if w_ and h_:
            pg["paper_cm"] = f"{twip_cm(w_)} x {twip_cm(h_)}"
        pg["orientation"] = s.get(W + "orient") or "portrait"
    pn = sect.find(W + "pgNumType")
    if pn is not None and pn.get(W + "start"):
        try:
            pg["page_num_start"] = int(pn.get(W + "start"))
        except (TypeError, ValueError):
            pass
    return pg


def parse_sections(z):
    """Return page settings per section in document order (body-end last)."""
    try:
        root = ET.fromstring(z.read("word/document.xml"))
    except KeyError:
        return []
    body = root.find(W + "body")
    sects = []
    if body is not None:
        for p in body.findall(W + "p"):
            ppr = p.find(W + "pPr")
            if ppr is not None:
                s = ppr.find(W + "sectPr")
                if s is not None:
                    sects.append(s)
        end = body.find(W + "sectPr")
        if end is not None:
            sects.append(end)
    if not sects:
        s = root.find(".//" + W + "sectPr")
        if s is not None:
            sects.append(s)
    return [_parse_sect_page(s) for s in sects]


def parse_page(z):
    """Page settings of the main (body-end) section, falling back to the first."""
    sections = parse_sections(z)
    if not sections:
        return {}
    return sections[-1] or next((p for p in sections if p), {})


def build_heading_map(z):
    """styleId -> 1-based heading level, following basedOn chains.

    Chinese templates rarely use ``heading 1`` directly: they define a style
    such as ``样式1`` with ``basedOn`` pointing at the built-in heading style.
    The outline level therefore has to be resolved recursively.
    """
    try:
        root = ET.fromstring(z.read("word/styles.xml"))
    except KeyError:
        return {}
    exclude = re.compile(r"^(toc|目录|caption|题注|header|footer|页眉|页脚|"
                         r"footnote|endnote|annotation|balloon)", re.I)
    info = {}
    for st in root.findall(W + "style"):
        if st.get(W + "type") != "paragraph":
            continue
        sid = st.get(W + "styleId")
        nm_el = st.find(W + "name")
        name = (nm_el.get(W + "val") if nm_el is not None else "") or ""
        based_el = st.find(W + "basedOn")
        based = based_el.get(W + "val") if based_el is not None else None
        lvl = None
        ppr = st.find(W + "pPr")
        if ppr is not None:
            ol = ppr.find(W + "outlineLvl")
            if ol is not None:
                try:
                    lvl = int(ol.get(W + "val")) + 1
                except (TypeError, ValueError):
                    lvl = None
        if lvl is None:
            m = re.search(r"(?:heading|标题)\s*(\d)", name, re.I) or \
                re.search(r"(?:heading|标题)\s*(\d)", sid or "", re.I)
            if m:
                lvl = int(m.group(1))
        info[sid] = {"name": name, "based": based, "lvl": lvl,
                     "excluded": bool(exclude.search(name) or exclude.search(sid or ""))}

    resolved = {}

    def resolve(sid, depth=0, seen=None):
        if sid is None or sid not in info or depth > 20:
            return None
        seen = seen or set()
        if sid in seen:
            return None
        seen.add(sid)
        rec = info[sid]
        if rec["excluded"]:
            return None
        if rec["lvl"]:
            return rec["lvl"]
        return resolve(rec["based"], depth + 1, seen)

    for sid in info:
        lvl = resolve(sid)
        if lvl:
            resolved[sid] = lvl
    return resolved


def parse_outline(z, limit=60):
    try:
        root = ET.fromstring(z.read("word/document.xml"))
    except KeyError:
        return [], Counter(), {}
    hmap = build_heading_map(z)
    body = root.find(W + "body")
    outline, levels = [], Counter()
    if body is None:
        return outline, levels, hmap
    for p in body.findall(W + "p"):
        ppr = p.find(W + "pPr")
        if ppr is None:
            continue
        st = ppr.find(W + "pStyle")
        if st is None:
            continue
        sid = st.get(W + "val")
        lvl = hmap.get(sid)
        if not lvl:
            continue
        txt = text_of(p).strip()
        if not txt or has_toc_pagenum(p):
            continue
        levels[lvl] += 1
        if len(outline) < limit:
            outline.append({"level": lvl, "text": txt[:60], "style": sid})
    return outline, levels, hmap


def dominant_body_style(z, hmap):
    """Most common paragraph style in the body, ignoring headings/TOC/cover.

    The template's ``Normal`` style may be 五号 while the actual body uses a
    named style; and its built-in ``Heading 1`` may be unused while real
    headings use ``样式1``.  Deriving from actual paragraphs avoids generating
    a document that is 22pt where the template is 18pt.
    """
    try:
        root = ET.fromstring(z.read("word/document.xml"))
    except KeyError:
        return None
    body = root.find(W + "body")
    if body is None:
        return None
    counts = Counter()
    started = False
    for p in body.findall(W + "p"):
        ppr = p.find(W + "pPr")
        sid = None
        if ppr is not None:
            st = ppr.find(W + "pStyle")
            if st is not None:
                sid = st.get(W + "val")
        if sid in hmap:
            started = True
            continue
        if not started:
            continue
        if not sid:
            # A paragraph without pStyle uses the document default (Normal).
            sid = "1"
        name = (sid or "").lower()
        if name.startswith("toc") or "封面" in name or "声明" in name or "图目录" in name:
            continue
        if text_of(p).strip():
            counts[sid] += 1
    return counts.most_common(1)[0][0] if counts else None


def _style_by_id(styles, sid):
    for st in styles:
        if st.get("styleId") == sid:
            return st
    return {}


def detect_table_style(z):
    try:
        root = ET.fromstring(z.read("word/document.xml"))
    except KeyError:
        return {}
    tbls = root.findall(".//" + W + "tbl")
    info = {"table_count": len(tbls)}
    if not tbls:
        return info
    borders = tbls[0].find(W + "tblPr/" + W + "tblBorders")
    if borders is not None:
        vals = {side: (borders.find(W + side).get(W + "val")
                       if borders.find(W + side) is not None else None)
                for side in ("top", "bottom", "left", "right", "insideH", "insideV")}
        info["borders"] = vals
        info["likely_three_line"] = (
            vals.get("left") in (None, "none", "nil")
            and vals.get("right") in (None, "none", "nil")
            and vals.get("insideV") in (None, "none", "nil"))
    return info


def _merged_style(styles, sid):
    """Resolve a style along its basedOn chain; child properties win."""
    by_id = {st.get("styleId"): st for st in styles}
    chain, seen = [], set()
    cur = sid
    while cur and cur in by_id and cur not in seen:
        seen.add(cur)
        chain.append(by_id[cur])
        cur = by_id[cur].get("based_on")
    merged = {}
    for st in reversed(chain):
        for k, v in st.items():
            if v is not None and k not in ("styleId", "name", "type", "based_on"):
                merged[k] = v
    return merged


def _line_body_fields(st):
    rule = st.get("line_rule") or "auto"
    body = {"line_spacing_rule": rule}
    if rule == "auto" or st.get("line_spacing_pt") is None:
        body["line_spacing"] = st.get("line_spacing") or 1.5
    else:
        body["line_spacing"] = 1.5  # 安全回退；实际由 line_spacing_pt 决定
        body["line_spacing_pt"] = st["line_spacing_pt"]
    return body


def build_profile(page, styles, outline=None, body_style_id=None):
    """Best-effort md2docx profile from the stylesheet and actual paragraphs."""
    outline = outline or []
    body_sid = body_style_id if body_style_id else None
    if not body_sid:
        fallback = find_style(styles, "normal", "正文", "body text")
        body_sid = fallback.get("styleId") if fallback else None
    normal = _merged_style(styles, body_sid)
    profile = {
        "page": page,
        "body": {
            "font_cn": normal.get("eastAsia_font") or "宋体",
            "font_en": normal.get("ascii_font") or "Times New Roman",
            "size_pt": normal.get("size_pt") or 12,
            "first_indent_chars": normal.get("first_indent_chars", 2),
            "align": normal.get("align") or "both",
            **_line_body_fields(normal),
        },
        "headings": {},
    }
    # The template may define built-in Heading 1/2 but actually use custom
    # styles (e.g. 样式1/样式2) in the document; prefer the style that is used.
    used = {}
    for item in outline:
        used.setdefault(item["level"], Counter())[item.get("style")] += 1
    for level in (1, 2, 3, 4):
        sid = None
        if used.get(level):
            sid = used[level].most_common(1)[0][0]
        else:
            fallback = find_style(styles, f"heading {level}", f"标题 {level}", f"标题{level}")
            sid = fallback.get("styleId") if fallback else None
        st = _merged_style(styles, sid)
        profile["headings"][str(level)] = {
            "font_cn": st.get("eastAsia_font") or profile["body"]["font_cn"],
            "font_en": st.get("ascii_font") or profile["body"]["font_en"],
            "size_pt": st.get("size_pt") or {1: 16, 2: 14, 3: 12, 4: 12}[level],
            "bold": st.get("bold", level <= 2),
            "align": st.get("align") or ("center" if level == 1 else "left"),
        }
    return profile


def find_style(styles, *names):
    for st in styles:
        if st.get("type") != "paragraph":
            continue
        n = (st.get("name") or "").lower()
        sid = (st.get("styleId") or "").lower()
        for want in names:
            if want == n or want == sid or want in n:
                return st
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="提取 Word 模板的排版规格")
    ap.add_argument("docx")
    ap.add_argument("--json", help="完整规格 JSON")
    ap.add_argument("--profile", help="供 md2docx.py --spec 使用的 profile JSON")
    args = ap.parse_args(argv)

    path = Path(args.docx)
    if not path.is_file():
        print(f"[FAIL] 文件不存在: {path}", file=sys.stderr)
        return 2
    try:
        z = zipfile.ZipFile(path)
    except Exception as exc:
        print(f"[FAIL] 无法打开 docx: {exc}", file=sys.stderr)
        return 2

    page = parse_page(z)
    styles = parse_styles(z)
    outline, levels, hmap = parse_outline(z)
    table = detect_table_style(z)
    body_style_id = dominant_body_style(z, hmap)
    profile = build_profile(page, styles, outline, body_style_id)
    result = {
        "file": str(path.resolve()),
        "page": page,
        "sections": parse_sections(z),
        "table": table,
        "heading_levels": dict(sorted(levels.items())),
        "heading_style_map": hmap,
        "outline_head": outline,
        "body_style_id": body_style_id,
        "style_total": len(styles),
        "key_styles": [s for s in styles if re.search(
            r"Heading|heading|标题|Normal|正文|Title|Caption|题注|TOC|目录|Reference|参考文献",
            str(s.get("name", "")) + str(s.get("styleId", "")))],
        "profile": profile,
    }

    print("=" * 62)
    print("模板规格:", path.name)
    print("=" * 62)
    print("\n【页面设置】")
    for k, v in page.items():
        print(f"  {k}: {v}")
    print("\n【标题层级统计】", result["heading_levels"])
    print("\n【结构骨架】")
    for o in outline:
        print(f"  {'  ' * (o['level'] - 1)}H{o['level']} {o['text']}")
    print("\n【关键样式】")
    for s in result["key_styles"][:20]:
        parts = [s.get("name") or s.get("styleId")]
        for key, label in (("eastAsia_font", "中文"), ("ascii_font", "西文"),
                           ("size_hao", "字号"), ("bold", "加粗"),
                           ("align", "对齐"), ("line_spacing", "行距"),
                           ("first_indent_chars", "首行缩进")):
            val = s.get(key)
            if val:
                parts.append(f"{label}={val}")
        print("  " + " | ".join(str(p) for p in parts))
    print("\n【表格】", table)
    print(f"\n样式总数: {len(styles)}")
    print("\n【md2docx profile】")
    print(json.dumps(profile, ensure_ascii=False, indent=2))

    if args.json:
        Path(args.json).write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
        print(f"\n完整规格: {args.json}")
    if args.profile:
        Path(args.profile).write_text(json.dumps(profile, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
        print(f"profile: {args.profile}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
