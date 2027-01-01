#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check a thesis/manuscript for structural completeness and citation hygiene.

Checks
------
* required sections present (摘要/关键词/Abstract/绪论/文献综述/研究设计/结论/参考文献);
* reference list numbering is continuous, each entry has a GB/T type tag and year;
* every in-text ``[n]`` resolves to a listed reference; uncited entries are flagged;
* table/figure numbering is continuous and every caption is cited in text;
* abstract length, keyword count, word count.

Usage
-----
    python check_manuscript.py paper.md
    python check_manuscript.py paper.docx --report check.md
    python check_manuscript.py paper.md --required 摘要,绪论,文献综述,研究设计,结论,参考文献

Exit codes: 0 pass (warnings allowed), 1 hard structural error.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

CJK = re.compile(r"[\u4e00-\u9fff]")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
REF_ENTRY = re.compile(r"^\s*\[(\d+)\]\s*(.+)$")
TABLE_CAP = re.compile(r"^\s*表\s*(\d+)(?:\s*[-—.]\s*(\d+))?")
FIG_CAP = re.compile(r"^\s*图\s*(\d+)(?:\s*[-—.]\s*(\d+))?")
TABLE_REF = re.compile(r"表\s*(\d+)(?:\s*[-—.]\s*(\d+))?")
FIG_REF = re.compile(r"图\s*(\d+)(?:\s*[-—.]\s*(\d+))?")
CITE = re.compile(r"\[(\d{1,3})(?:[-,，]\s*\d{1,3})*\]")
DOI = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", re.I)
TYPE_TAG = re.compile(r"\[(J|M|D|C|R|N|S|P|EB/OL|EB)\]")

DEFAULT_REQUIRED = ["摘要", "关键词", "Abstract", "绪论", "文献综述",
                    "研究设计", "结论", "参考文献"]
ALIASES = {
    "绪论": ["绪论", "引言", "导论", "introduction"],
    "文献综述": ["文献综述", "文献回顾", "literature review"],
    "研究设计": ["研究设计", "研究假设", "模型设定", "research design"],
    "结论": ["结论", "结论与政策建议", "conclusion"],
    "参考文献": ["参考文献", "references"],
    "摘要": ["摘要", "abstract"],
    "关键词": ["关键词", "关键字", "keywords"],
}


def _guess_heading_level(text: str) -> int:
    """Fallback for Chinese templates using direct formatting instead of styles."""
    t = (text or "").strip()
    if re.match(r"^[一二三四五六七八九十百]+、", t) or re.match(r"^第[一二三四五六七八九十百]+[章节]", t):
        return 1
    if re.match(r"^[（(][一二三四五六七八九十百]+[）)]", t):
        return 2
    if re.match(r"^\d+(?:\.\d+)+[、.．]?\s*\S", t) and len(t) < 60:
        return 3
    return 0


def read_blocks(path: Path):
    if path.suffix.lower() == ".docx":
        try:
            from docx import Document
            from docx.oxml.ns import qn
            from extract_template_spec import build_heading_map
        except ImportError:
            raise SystemExit("[FAIL] 读取 docx 需要 python-docx")
        try:
            with zipfile.ZipFile(path) as z:
                hmap = build_heading_map(z)
        except (OSError, zipfile.BadZipFile):
            hmap = {}
        doc = Document(path)
        sid_to_name = {getattr(st, "style_id", ""): (st.name or "") for st in doc.styles}
        blocks = []
        for child in doc.element.body:
            if child.tag == qn("w:p"):
                text = "".join(t.text or "" for t in child.iter(qn("w:t"))).strip()
                if not text:
                    continue
                ppr = child.find(qn("w:pPr"))
                sid = ""
                if ppr is not None:
                    st = ppr.find(qn("w:pStyle"))
                    if st is not None:
                        sid = st.get(qn("w:val")) or ""
                    ol = ppr.find(qn("w:outlineLvl"))
                else:
                    ol = None
                style = sid_to_name.get(sid, "")
                level = hmap.get(sid, 0)
                if not level:
                    m = re.match(r"^(?:heading|标题)\s*(\d)", style, re.I)
                    if m:
                        level = int(m.group(1))
                    elif ol is not None and ol.get(qn("w:val")) is not None:
                        level = int(ol.get(qn("w:val"))) + 1
                    else:
                        level = _guess_heading_level(text)
                blocks.append({"text": text, "level": level, "style": style or sid})
            elif child.tag == qn("w:tbl"):
                for row in child.findall(qn("w:tr")):
                    cells = ["".join(t.text or "" for t in tc.iter(qn("w:t"))).strip()
                             for tc in row.findall(qn("w:tc"))]
                    blocks.append({"text": " | ".join(cells), "level": 0, "style": "Table"})
        return blocks
    blocks = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        m = HEADING.match(line)
        if m:
            blocks.append({"text": m.group(2).strip(), "level": len(m.group(1)),
                           "style": "Heading"})
        elif line.strip():
            blocks.append({"text": line.strip(), "level": 0, "style": "Body"})
    return blocks


def norm(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def find_section(blocks, aliases):
    for i, b in enumerate(blocks):
        if b["level"] and any(norm(a) in norm(b["text"]) for a in aliases):
            return i
    return None


def section_text(blocks, start):
    out = []
    for b in blocks[start + 1:]:
        if b["level"] and b["level"] <= blocks[start]["level"]:
            break
        out.append(b["text"])
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="论文结构、参考文献、图表编号检查")
    ap.add_argument("paper")
    ap.add_argument("--report", help="Markdown 报告")
    ap.add_argument("--required", default=",".join(DEFAULT_REQUIRED),
                    help="必需章节，逗号分隔")
    args = ap.parse_args(argv)

    path = Path(args.paper)
    if not path.is_file():
        print(f"[FAIL] 文件不存在: {path}", file=sys.stderr)
        return 2
    blocks = read_blocks(path)
    text = "\n".join(b["text"] for b in blocks)
    errors, warnings = [], []
    report = ["# 论文完整性检查", "", f"- 文件：`{path}`", ""]

    # ---- structure ----
    required = [x.strip() for x in args.required.split(",") if x.strip()]
    report += ["## 章节结构", ""]
    for req in required:
        aliases = ALIASES.get(req, [req])
        idx = find_section(blocks, aliases)
        if idx is None and req == "关键词":
            idx = next((i for i, b in enumerate(blocks)
                        if re.match(r"^\**\s*(关键词|关键字|keywords?)\**\s*[：:]",
                                    b["text"], re.I)), None)
        if idx is None and req == "摘要":
            idx = next((i for i, b in enumerate(blocks)
                        if re.match(r"^\**\s*(摘要|abstract)\**\s*[：:]?", b["text"], re.I)),
                       None)
        if idx is None:
            errors.append(f"缺少必需章节：{req}")
            report.append(f"- [ ] {req}  **缺失**")
        else:
            report.append(f"- [x] {req}（{blocks[idx]['text'][:30]}）")

    # ---- abstract length / keywords ----
    abs_idx = find_section(blocks, ALIASES["摘要"])
    if abs_idx is not None:
        body = section_text(blocks, abs_idx)
        zh_chars = len(CJK.findall(body))
        if zh_chars and not (200 <= zh_chars <= 1200):
            warnings.append(f"中文摘要 {zh_chars} 字，通常 300–800 字，请核对学校要求")
        report.append(f"- 摘要字数（中文字符）：{zh_chars}")
    kw_idx = find_section(blocks, ALIASES["关键词"])
    kw_line = blocks[kw_idx]["text"] if kw_idx is not None else None
    if kw_line is None:
        for b in blocks:
            if re.match(r"^\**\s*(关键词|关键字|keywords?)\**\s*[：:]", b["text"], re.I):
                kw_line = b["text"]
                break
    if kw_line is not None:
        payload = re.sub(r"^\**\s*(关键词|关键字|keywords?)\**\s*[：:]\s*", "", kw_line, flags=re.I)
        payload = payload.replace("**", "")
        sep = "；" if "；" in payload else (";" if ";" in payload else ("，" if "，" in payload else ","))
        kws = [k for k in payload.split(sep) if k.strip()]
        if len(kws) < 3:
            warnings.append(f"关键词仅 {len(kws)} 个，通常 3–5 个")
        report.append(f"- 关键词：{len(kws)} 个")
    else:
        report.append("- [ ] 关键词  **缺失**")

    # ---- references ----
    ref_idx = find_section(blocks, ALIASES["参考文献"])
    entries = []
    if ref_idx is None:
        errors.append("缺少参考文献章节")
    else:
        lines = [b["text"] for b in blocks[ref_idx + 1:]]
        current = None
        for line in lines:
            m = REF_ENTRY.match(line)
            if m:
                if current:
                    entries.append(current)
                current = {"num": int(m.group(1)), "text": m.group(2)}
            elif current is not None:
                current["text"] += " " + line
        if current:
            entries.append(current)
        nums = [e["num"] for e in entries]
        report += ["", "## 参考文献", "", f"- 条数：{len(entries)}"]
        if nums and nums != list(range(1, len(nums) + 1)):
            errors.append("参考文献编号不连续或未从 [1] 开始")
            report.append(f"- 编号：{nums[:10]}... **不连续**")
        else:
            report.append("- 编号连续")
        bad_type = [e["num"] for e in entries if not TYPE_TAG.search(e["text"])]
        if bad_type:
            warnings.append(f"参考文献缺少 [J]/[M]/[D] 等类型标识：{bad_type[:8]}")
        bad_year = [e["num"] for e in entries if not re.search(r"(19|20)\d{2}", e["text"])]
        if bad_year:
            warnings.append(f"参考文献缺少年份：{bad_year[:8]}")
        dois = [DOI.search(e["text"]).group(0).lower() for e in entries if DOI.search(e["text"])]
        if len(dois) != len(set(dois)):
            warnings.append("参考文献中存在重复 DOI")
        titles = [norm(re.sub(r"\[[JMDCREBNSP/]+\]", "", e["text"]))[-40:] for e in entries]
        if len(titles) != len(set(titles)):
            warnings.append("参考文献中疑似有重复条目")

        # in-text citations: drop the reference section itself
        before = "\n".join(b["text"] for b in blocks[: ref_idx])
        cited = set()
        for m in CITE.finditer(before):
            cited.add(int(m.group(1)))
            for part in re.findall(r"\d+", m.group(0)):
                cited.add(int(part))
        missing = sorted(n for n in cited if n > len(entries))
        uncited = sorted(set(nums) - cited)
        report.append(f"- 正文引用编号：{len(cited)} 个")
        if missing:
            errors.append(f"正文引用了不存在的参考文献：{missing}")
        if uncited:
            warnings.append(f"参考文献未被正文引用：{uncited[:10]}")
        report.append(f"- 未被引用：{uncited[:10] if uncited else '无'}")

    # ---- tables / figures ----
    report += ["", "## 图表编号", ""]
    for label, cap_re, ref_re in (("表", TABLE_CAP, TABLE_REF), ("图", FIG_CAP, FIG_REF)):
        caps = []
        for b in blocks:
            m = cap_re.match(b["text"])
            if m:
                caps.append((int(m.group(1)), int(m.group(2) or 0)))
        if not caps:
            report.append(f"- {label}：未发现题注")
            continue
        nums = [c[1] if c[1] else c[0] for c in caps]
        refs = set()
        for b in blocks:
            if cap_re.match(b["text"]):
                continue
            for m in ref_re.finditer(b["text"]):
                refs.add(int(m.group(2) or m.group(1)))
        never = sorted(set(nums) - refs)
        report.append(f"- {label}：{len(caps)} 个，编号 {nums[:8]}{'...' if len(nums) > 8 else ''}")
        if never:
            warnings.append(f"{label}题注未在正文中引用：{never[:8]}")

    # ---- length ----
    zh = len(CJK.findall(text))
    en = len(re.findall(r"\b[A-Za-z]{2,}\b", text))
    report += ["", "## 篇幅", "", f"- 中文字符：{zh}", f"- 英文词：{en}"]

    report += ["", "## 结论", ""]
    if errors:
        report += [f"- **{len(errors)} 个硬错误**"] + [f"  - {e}" for e in errors]
    else:
        report.append("- 结构检查通过")
    if warnings:
        report += [f"- {len(warnings)} 个提醒"] + [f"  - {w}" for w in warnings]

    if args.report:
        Path(args.report).write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
