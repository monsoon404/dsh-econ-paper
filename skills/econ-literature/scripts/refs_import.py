#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Import citation records exported from CNKI, Wanfang, EndNote, RefWorks, RIS, BibTeX.

Why this exists: CNKI has no public search API and full-text PDFs need an
institutional login, so the reproducible workflow is

    1. user logs in and exports the records (参考文献 / EndNote / RefWorks),
    2. this script turns the export into ``refs.json`` + BibTeX/RIS,
    3. ``fetch_oa.py`` legally downloads open-access PDFs where available,
    4. citations are formatted with ``cite_format.py``.

Supported inputs
----------------
* CNKI "参考文献" plain text (``[1] 作者. 题名[J]. 刊名, 2020, 12(3): 45-67.``)
* RIS (``TY  - JOUR``), used by CNKI/EndNote/Zotero
* EndNote (``%0 Journal Article``)
* RefWorks tagged (``RT Journal Article``)
* BibTeX (``@article{...}``)
* CSV with title/authors/year/journal/doi columns

Usage
-----
    python refs_import.py cnki_export.txt --out refs.json
    python refs_import.py cnki.enw --bib refs.bib --ris refs.ris
    python refs_import.py export.txt --format cnki --merge refs.json
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cite_format  # noqa: E402

CJK = re.compile(r"[\u4e00-\u9fff]")
TYPE_MAP = {"J": "J", "M": "M", "D": "D", "C": "C", "R": "R", "EB": "EB",
            "EB/OL": "EB", "N": "N", "S": "S", "P": "P", "JOUR": "J",
            "BOOK": "M", "THES": "D", "CONF": "C", "RPRT": "R", "ELEC": "EB",
            "GEN": "J", "ARTICLE": "J", "BOOK SECTION": "C"}


def read_text(path: Path) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return path.read_text(encoding=enc).replace("\ufeff", "")
        except UnicodeDecodeError:
            continue
    return ""


def detect(path: Path, text: str) -> str:
    suffix = path.suffix.lower()
    head = text.lstrip()[:400]
    if suffix == ".json":
        return "json"
    if suffix == ".csv":
        return "csv"
    if head.startswith("TY  -") or "\nTY  -" in head:
        return "ris"
    if head.startswith("%0 "):
        return "endnote"
    if re.match(r"^(RT|A1|T1)\s", head, re.M):
        return "refworks"
    if head.startswith("@") or "\n@" in head:
        return "bibtex"
    if re.search(r"^\s*\[\d+\]", text, re.M):
        return "cnki"
    return "cnki"


def split_authors(s: str) -> list[str]:
    s = re.sub(r",?\s*(等|et al\.?)\s*$", "", (s or "").strip(), flags=re.I)
    parts = re.split(r"[,，;；]", s)
    return [p.strip().strip(".") for p in parts if p.strip() and p.strip() not in ("等", "et al")]


def base_record(**kw) -> dict:
    rec = {
        "id": "", "type": "J", "title": "", "authors": [], "year": None,
        "journal": "", "volume": "", "issue": "", "first_page": "", "last_page": "",
        "doi": "", "publisher": "", "place": "", "url": "", "abstract": "",
        "language": "", "source_db": "", "verified": False, "needs_review": True,
        "notes": "",
    }
    rec.update(kw)
    if not rec["language"]:
        rec["language"] = "zh" if CJK.search(rec.get("title") or "") else "en"
    if rec["doi"]:
        rec["doi"] = cite_format.clean_doi(rec["doi"])
    return rec


def parse_cnki(text: str) -> list[dict]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Join wrapped lines: an entry starts with [n]; subsequent lines belong to it
    blocks = re.split(r"\n(?=\s*\[\d+\])", "\n" + text.strip())
    out = []
    for block in blocks:
        block = re.sub(r"^\s*\[\d+\]\s*", "", block.strip())
        block = re.sub(r"\s*\n\s*", " ", block).strip()
        if not block:
            continue
        m = re.match(r"^(?P<authors>.+?)[.．]\s*(?P<title>.+?)\s*"
                     r"\[(?P<type>[A-Za-z/]+)\][.．]?\s*(?P<rest>.*)$", block)
        if not m:
            # Some exports omit the [J] tag; keep the raw line for manual review
            out.append(base_record(title=block, type="J", source_db="CNKI",
                                   notes="未能解析类型标记，需人工核对"))
            continue
        rest = m.group("rest").strip()
        rec = base_record(
            type=TYPE_MAP.get(m.group("type").upper(), "J"),
            title=m.group("title").strip().rstrip("."),
            authors=split_authors(m.group("authors")),
            source_db="CNKI",
        )
        year_m = re.search(r"((?:19|20)\d{2})", rest)
        rest_wo_year = rest
        if year_m:
            rec["year"] = int(year_m.group(1))
            rest_wo_year = rest[:year_m.start()] + rest[year_m.end():]
        doi_m = re.search(r"DOI\s*[:：]\s*([^\s]+)", rest, re.I)
        if doi_m:
            rec["doi"] = doi_m.group(1).rstrip(".")
        url_m = re.search(r"(https?://\S+)", rest)
        if url_m:
            rec["url"] = url_m.group(1).rstrip(".")
        # pages: last "a-b" or single page after a colon
        pg = re.search(r":\s*(\d+)\s*[-–—]\s*(\d+)", rest)
        if pg:
            rec["first_page"], rec["last_page"] = pg.group(1), pg.group(2)
        else:
            pg1 = re.search(r":\s*(\d+)\s*\.?$", rest)
            if pg1:
                rec["first_page"] = pg1.group(1)
        # volume(issue), parsed after removing the year so 2022(5) is not a volume
        vol = re.search(r",\s*(\d+)\s*\((\d+)\)", rest_wo_year)
        if vol:
            rec["volume"], rec["issue"] = vol.group(1), vol.group(2)
        else:
            vol1 = re.search(r",\s*(\d+)\s*(?:[:.]|$)", rest_wo_year)
            if vol1:
                rec["volume"] = vol1.group(1)
            iss = re.search(r"\((\d+)\)", rest_wo_year)
            if iss:
                rec["issue"] = iss.group(1)
        # journal / publisher: text before the first comma-year or comma-volume
        head = re.split(r",\s*(?:19|20)\d{2}", rest)[0]
        head = re.split(r",\s*\d+\s*\(", head)[0].strip().strip(".")
        if rec["type"] in ("J", "C"):
            rec["journal"] = head
        else:
            if ":" in head:
                place, pub = head.split(":", 1)
                rec["place"], rec["publisher"] = place.strip(), pub.strip()
            else:
                rec["publisher"] = head
        out.append(rec)
    return out


def parse_ris(text: str) -> list[dict]:
    out, cur = [], {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^([A-Z][A-Z0-9])\s{2,}-\s?(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur = {"TY": val, "AU": [], "KW": []}
        elif tag == "ER":
            if cur:
                out.append(ris_to_record(cur))
            cur = {}
        elif tag in ("AU", "A1"):
            cur.setdefault("AU", []).append(val)
        elif tag in ("TI", "T1"):
            cur["TI"] = val
        elif tag in ("JO", "JF", "T2", "JA"):
            cur.setdefault("JO", val)
        elif tag in ("PY", "Y1", "DA"):
            cur.setdefault("PY", val)
        elif tag == "VL":
            cur["VL"] = val
        elif tag == "IS":
            cur["IS"] = val
        elif tag == "SP":
            cur["SP"] = val
        elif tag == "EP":
            cur["EP"] = val
        elif tag == "DO":
            cur["DO"] = val
        elif tag == "UR":
            cur["UR"] = val
        elif tag == "AB":
            cur["AB"] = val
        elif tag in ("PB", "PP", "CY"):
            cur[tag] = val
        elif tag == "LA":
            cur["LA"] = val
    if cur:
        out.append(ris_to_record(cur))
    return out


def ris_to_record(cur) -> dict:
    year_m = re.search(r"((?:19|20)\d{2})", cur.get("PY", "") or "")
    return base_record(
        type=TYPE_MAP.get((cur.get("TY") or "JOUR").upper(), "J"),
        title=cur.get("TI", ""), authors=cur.get("AU", []),
        year=int(year_m.group(1)) if year_m else None,
        journal=cur.get("JO", ""), volume=cur.get("VL", ""), issue=cur.get("IS", ""),
        first_page=cur.get("SP", ""), last_page=cur.get("EP", ""),
        doi=cur.get("DO", ""), url=cur.get("UR", ""), abstract=cur.get("AB", ""),
        publisher=cur.get("PB", ""), place=cur.get("PP", "") or cur.get("CY", ""),
        language=cur.get("LA", ""), source_db="RIS",
    )


def parse_endnote(text: str) -> list[dict]:
    out, cur = [], {}
    for line in text.splitlines():
        if not line.startswith("%"):
            continue
        tag, _, val = line.partition(" ")
        val = val.strip()
        if tag == "%0":
            if cur:
                out.append(endnote_to_record(cur))
            cur = {"%0": val, "%A": []}
        else:
            if tag in ("%A", "%E"):
                cur.setdefault("%A", []).append(val)
            else:
                cur[tag] = val
    if cur:
        out.append(endnote_to_record(cur))
    return out


def endnote_to_record(cur) -> dict:
    date = cur.get("%D", "")
    year_m = re.search(r"((?:19|20)\d{2})", date)
    pages = cur.get("%P", "")
    fp, _, lp = pages.partition("-")
    return base_record(
        type=TYPE_MAP.get(re.split(r"[ ,]", (cur.get("%0") or "J").upper())[0], "J"),
        title=cur.get("%T", ""), authors=cur.get("%A", []),
        year=int(year_m.group(1)) if year_m else None,
        journal=cur.get("%J", "") or cur.get("%B", ""),
        volume=cur.get("%V", ""), issue=cur.get("%N", ""),
        first_page=fp or "", last_page=lp or "",
        doi=cur.get("%R", ""), url=cur.get("%U", ""),
        abstract=cur.get("%X", ""), publisher=cur.get("%I", ""),
        place=cur.get("%C", ""), source_db="EndNote",
        notes="; ".join(cur.get("%K", "").split("\n")) if cur.get("%K") else "",
    )


def parse_refworks(text: str) -> list[dict]:
    out, cur = [], {}
    for line in text.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9])\s(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "RT":
            if cur:
                out.append(refworks_to_record(cur))
            cur = {"RT": val, "A1": []}
        elif tag in ("A1", "AU"):
            cur.setdefault("A1", []).append(val)
        else:
            cur[tag] = val
    if cur:
        out.append(refworks_to_record(cur))
    return out


def refworks_to_record(cur) -> dict:
    year_m = re.search(r"((?:19|20)\d{2})", cur.get("YR", "") or cur.get("FD", ""))
    return base_record(
        type=TYPE_MAP.get(re.split(r"[ ,]", (cur.get("RT") or "J").upper())[0], "J"),
        title=cur.get("T1", "") or cur.get("TI", ""),
        authors=cur.get("A1", []),
        year=int(year_m.group(1)) if year_m else None,
        journal=cur.get("JF", "") or cur.get("JO", ""),
        volume=cur.get("VO", ""), issue=cur.get("IS", ""),
        first_page=cur.get("SP", ""), last_page=cur.get("OP", ""),
        doi=cur.get("DO", ""), url=cur.get("UL", ""), abstract=cur.get("AB", ""),
        publisher=cur.get("PB", ""), source_db="RefWorks",
    )


def parse_bibtex(text: str) -> list[dict]:
    out = []
    for m in re.finditer(r"@(\w+)\s*\{", text):
        typ = m.group(1).lower()
        i = m.end()
        depth = 1
        while i < len(text) and depth:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[m.end(): i - 1]
        fields = {}
        for fm in re.finditer(r"(\w+)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\")", body):
            key = fm.group(1).lower()
            val = fm.group(2).strip()
            val = val[1:-1] if val[:1] in "{\"" else val
            fields[key] = re.sub(r"\s+", " ", val).strip()
        pages = fields.get("pages", "")
        fp, _, lp = pages.replace("--", "-").partition("-")
        year_m = re.search(r"((?:19|20)\d{2})", fields.get("year", ""))
        authors = [a.strip() for a in re.split(r"\s+and\s+", fields.get("author", "")) if a.strip()]
        out.append(base_record(
            type=TYPE_MAP.get(typ.upper(), "J"),
            title=fields.get("title", ""), authors=authors,
            year=int(year_m.group(1)) if year_m else None,
            journal=fields.get("journal", "") or fields.get("booktitle", ""),
            volume=fields.get("volume", ""), issue=fields.get("number", ""),
            first_page=fp or "", last_page=lp or "",
            doi=fields.get("doi", ""), url=fields.get("url", ""),
            publisher=fields.get("publisher", ""), source_db="BibTeX",
        ))
    return out


def parse_csv(path: Path) -> list[dict]:
    out = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            lower = {str(k).lower().strip(): v for k, v in row.items() if k}
            authors = lower.get("authors") or lower.get("author") or ""
            pages = lower.get("pages") or ""
            fp, _, lp = pages.partition("-")
            out.append(base_record(
                title=lower.get("title", ""), authors=split_authors(authors),
                year=int(re.search(r"\d{4}", lower.get("year", "")).group()) if re.search(r"\d{4}", lower.get("year", "")) else None,
                journal=lower.get("journal", ""), volume=lower.get("volume", ""),
                issue=lower.get("issue", ""), first_page=fp, last_page=lp,
                doi=lower.get("doi", ""), url=lower.get("url", ""),
                source_db=lower.get("source", "CSV"),
            ))
    return out


def dedupe(records: list[dict]):
    merged, order, dups = {}, [], 0
    for rec in records:
        key = ("doi:" + rec["doi"].lower()) if rec.get("doi") else \
            ("t:" + cite_format.norm_title(rec["title"]) + "|" + str(rec.get("year") or ""))
        if key in merged:
            dups += 1
            base = merged[key]
            for f in ("journal", "volume", "issue", "first_page", "last_page",
                      "doi", "year", "abstract", "url"):
                if not base.get(f) and rec.get(f):
                    base[f] = rec[f]
            if len(rec.get("authors") or []) > len(base.get("authors") or []):
                base["authors"] = rec["authors"]
            continue
        merged[key] = dict(rec)
        order.append(key)
    return [merged[k] for k in order], dups


def finalize(records):
    out = []
    for i, rec in enumerate(records, 1):
        rec["id"] = str(i)
        rec["missing_fields"] = cite_format.check_record(rec)
        rec["needs_review"] = bool(rec["missing_fields"]) or not rec.get("verified")
        out.append(rec)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="导入知网/EndNote/RefWorks/RIS/BibTeX 题录")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--format", choices=["auto", "cnki", "ris", "endnote", "refworks",
                                         "bibtex", "json", "csv"], default="auto")
    ap.add_argument("--out", help="refs.json 输出路径")
    ap.add_argument("--merge", help="与已有 refs.json 合并")
    ap.add_argument("--bib", help="输出 BibTeX")
    ap.add_argument("--ris", help="输出 RIS")
    ap.add_argument("--csv-out", help="输出扁平 CSV")
    args = ap.parse_args(argv)

    records = []
    for pattern in args.files:
        p = Path(pattern)
        if not p.is_file():
            print(f"[WARN] 跳过不存在的文件: {p}", file=sys.stderr)
            continue
        text = read_text(p)
        fmt = detect(p, text) if args.format == "auto" else args.format
        if fmt == "json":
            data = json.loads(text)
            items = data.get("items", data) if isinstance(data, dict) else data
            records += [base_record(**{k: v for k, v in r.items() if k in base_record()}) for r in items]
        elif fmt == "csv":
            records += parse_csv(p)
        elif fmt == "ris":
            records += parse_ris(text)
        elif fmt == "endnote":
            records += parse_endnote(text)
        elif fmt == "refworks":
            records += parse_refworks(text)
        elif fmt == "bibtex":
            records += parse_bibtex(text)
        else:
            records += parse_cnki(text)
        print(f"  {p.name}: {fmt}")

    if args.merge and Path(args.merge).is_file():
        data = json.loads(Path(args.merge).read_text(encoding="utf-8-sig"))
        old = data.get("items", data) if isinstance(data, dict) else data
        records = old + records
    if not records:
        print("[FAIL] 没有解析到任何记录；检查导出格式或用 --format 指定。", file=sys.stderr)
        return 1
    records, dups = dedupe(records)
    records = finalize(records)

    missing = sum(1 for r in records if r["missing_fields"])
    print(f"\n共 {len(records)} 条（去重 {dups} 条；题录不全 {missing} 条）")
    for r in records:
        cite = cite_format.format_ref(r, "gbt7714", int(r["id"]))
        print(f"[{r['id']}] {cite}")
        if r["missing_fields"]:
            print(f"     ! 缺少：{'、'.join(r['missing_fields'])}")
    payload = {"schema": "econ-refs/1",
               "generated_at": datetime.now().isoformat(timespec="seconds"),
               "items": records}
    if args.out:
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
        print(f"\nJSON: {args.out}")
    if args.bib:
        Path(args.bib).write_text(
            "\n\n".join(cite_format.fmt_bibtex(r, i) for i, r in enumerate(records, 1)),
            encoding="utf-8")
    if args.ris:
        Path(args.ris).write_text(
            "\n\n".join(cite_format.fmt_ris(r) for r in records), encoding="utf-8")
    if args.csv_out:
        with Path(args.csv_out).open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["id", "authors", "year", "title", "journal", "volume",
                        "issue", "pages", "doi", "source_db", "needs_review"])
            for r in records:
                w.writerow([r["id"], "; ".join(r["authors"]), r["year"], r["title"],
                            r["journal"], r["volume"], r["issue"],
                            f"{r['first_page']}-{r['last_page']}".strip("-"),
                            r["doi"], r["source_db"], r["needs_review"]])
    return 0


if __name__ == "__main__":
    sys.exit(main())
