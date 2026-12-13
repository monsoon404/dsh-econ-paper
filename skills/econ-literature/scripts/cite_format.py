#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Format bibliographic records as GB/T 7714-2015, APA 7, Chicago, AEA, BibTeX, RIS.

The canonical record is the ``refs.json`` shape produced by ``lit_search.py``
and ``refs_import.py``::

    {"id": "...", "type": "J", "title": "...", "authors": ["..."],
     "year": 2020, "journal": "...", "volume": "12", "issue": "3",
     "first_page": "45", "last_page": "67", "doi": "...", "publisher": "...",
     "place": "...", "url": "...", "language": "zh", "verified": false}

Rules that matter for Chinese economics papers:

* GB/T 7714 uses ``FAMILY G`` for English names but keeps Chinese names as-is;
  do **not** flip Chinese pinyin names (``Liu Weijiang`` must stay that way).
* More than three authors: ``, 等`` for Chinese records, ``, et al`` otherwise.
* Never invent a missing journal/year: emit ``[缺刊名]`` / ``[缺年份]`` and let
  the caller mark the record as needing verification.

Usage
-----
    python cite_format.py refs.json --style gbt7714
    python cite_format.py refs.json --style apa --sort year --json-out formatted.json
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

CJK = re.compile(r"[\u4e00-\u9fff]")
TYPE_LABEL = {"J": "J", "M": "M", "D": "D", "C": "C", "R": "R", "EB": "EB/OL",
              "N": "N", "S": "S", "P": "P"}
TYPE_MAP = {
    "journal-article": "J", "article": "J", "book": "M", "monograph": "M",
    "book-chapter": "C", "proceedings-article": "C", "dissertation": "D",
    "thesis": "D", "report": "R", "dataset": "R", "posted-content": "EB",
    "preprint": "EB", "web": "EB",
}


def has_cjk(s: str) -> bool:
    return bool(CJK.search(s or ""))


def norm_title(t: str) -> str:
    """Normalized title key for de-duplication across databases."""
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", (t or "").lower())


def squash_cjk(s: str) -> str:
    """Crossref splits Chinese names as family='易', given='其国'; join them."""
    return re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", (s or "").strip())


def clean_doi(doi: str | None) -> str:
    if not doi:
        return ""
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", str(doi).strip(), flags=re.I)


def split_name(name: str) -> tuple[str, str]:
    """Return (family, given) without guessing across scripts.

    Handles ``Vandermerwe, S.``, ``VANDERMERWE S``, ``Sandra Vandermerwe`` and
    Chinese names (returned unchanged in the family slot).
    """
    n = (name or "").strip().strip(".")
    if not n:
        return "", ""
    if has_cjk(n):
        return n, ""
    if "," in n:
        family, given = n.split(",", 1)
        return family.strip(), given.strip()
    parts = n.split()
    if len(parts) == 1:
        return parts[0], ""
    # All-caps family followed by initials: "VANDERMERWE S"
    if parts[-1].replace(".", "").isupper() and len(parts[-1].replace(".", "")) <= 3:
        return parts[0], " ".join(parts[1:])
    # "Sandra Vandermerwe" / "S. Vandermerwe"
    return parts[-1], " ".join(parts[:-1])


def initials(given: str) -> str:
    return " ".join(p[0].upper() for p in re.split(r"[\s\.\-]+", given) if p)


def initials_dotted(given: str) -> str:
    return " ".join(p[0].upper() + "." for p in re.split(r"[\s\.\-]+", given) if p)


def gbt_authors(authors: list[str], zh: bool) -> str:
    if not authors:
        return "[缺作者]"
    out = []
    for name in authors[:3]:
        if zh or has_cjk(name):
            out.append(squash_cjk(name))
        else:
            family, given = split_name(name)
            out.append(f"{family.upper()} {initials(given)}".strip())
    text = ", ".join(out)
    if len(authors) > 3:
        text += ", 等" if zh else ", et al"
    return text


def apa_authors(authors: list[str]) -> str:
    if not authors:
        return "[缺作者]"
    out = []
    for name in authors:
        if has_cjk(name):
            out.append(squash_cjk(name))
        else:
            family, given = split_name(name)
            ini = initials_dotted(given)
            out.append(f"{family}, {ini}".strip().rstrip(","))
    if len(out) == 1:
        return out[0]
    if len(out) == 2:
        return f"{out[0]}, & {out[1]}"
    if len(out) <= 20:
        return ", ".join(out[:-1]) + f", & {out[-1]}"
    return ", ".join(out[:19]) + ", ... " + out[-1]


def chicago_authors(authors: list[str]) -> str:
    if not authors:
        return "[缺作者]"
    out = []
    for i, name in enumerate(authors):
        if has_cjk(name):
            out.append(squash_cjk(name))
            continue
        family, given = split_name(name)
        out.append(f"{family}, {given}" if i == 0 else f"{given} {family}")
    if len(out) == 1:
        return out[0]
    if len(out) == 2:
        return f"{out[0]}, and {out[1]}"
    return ", ".join(out[:-1]) + f", and {out[-1]}"


def pages(rec) -> str:
    fp, lp = rec.get("first_page"), rec.get("last_page")
    if fp and lp and str(fp) != str(lp):
        return f"{fp}-{lp}"
    return str(fp or "")


def fmt_gbt(rec) -> str:
    zh = has_cjk(rec.get("title", "")) or (rec.get("language") or "").lower().startswith("zh")
    au = gbt_authors(rec.get("authors") or [], zh)
    title = (rec.get("title") or "[缺题名]").rstrip(".")
    typ = TYPE_LABEL.get((rec.get("type") or "J").upper(), "J")
    year = rec.get("year") or "[缺年份]"
    journal = rec.get("journal") or rec.get("publisher") or "[缺刊名/出版者]"
    vol, iss = rec.get("volume") or "", rec.get("issue") or ""
    pg = pages(rec)
    s = f"{au}. {title}[{typ}]. {journal}, {year}"
    if typ in ("J", "C"):
        if vol:
            s += f", {vol}"
            if iss:
                s += f"({iss})"
        elif iss:
            s += f"({iss})"
        if pg:
            s += f": {pg}"
    elif typ in ("M", "D", "R"):
        place = rec.get("place") or ""
        pub = rec.get("publisher") or rec.get("journal") or ""
        if place or pub:
            s = f"{au}. {title}[{typ}]. " + (f"{place}: " if place else "") + f"{pub}, {year}"
        if pg:
            s += f": {pg}"
    s += "."
    doi = clean_doi(rec.get("doi"))
    if doi:
        s += f" DOI:{doi}."
    elif rec.get("url"):
        s += f" {rec['url']}."
    return s


def fmt_apa(rec) -> str:
    au = apa_authors(rec.get("authors") or [])
    year = rec.get("year") or "n.d."
    title = rec.get("title") or "[缺题名]"
    journal = rec.get("journal") or ""
    vol, iss = rec.get("volume") or "", rec.get("issue") or ""
    pg = pages(rec)
    s = f"{au} ({year}). {title}."
    if journal:
        s += f" *{journal}*"
        if vol:
            s += f", *{vol}*"
            if iss:
                s += f"({iss})"
        elif iss:
            s += f"({iss})"
        if pg:
            s += f", {pg}"
        s += "."
    doi = clean_doi(rec.get("doi"))
    if doi:
        s += f" https://doi.org/{doi}"
    elif rec.get("url"):
        s += f" {rec['url']}"
    return s


def fmt_chicago(rec) -> str:
    au = chicago_authors(rec.get("authors") or [])
    year = rec.get("year") or "n.d."
    title = rec.get("title") or "[缺题名]"
    journal = rec.get("journal") or ""
    vol, iss = rec.get("volume") or "", rec.get("issue") or ""
    pg = pages(rec)
    s = f'{au}. {year}. "{title}."'
    if journal:
        s += f" *{journal}*"
        if vol:
            s += f" {vol}"
            if iss:
                s += f" ({iss})"
        elif iss:
            s += f" ({iss})"
        if pg:
            s += f": {pg}"
        s += "."
    doi = clean_doi(rec.get("doi"))
    if doi:
        s += f" https://doi.org/{doi}."
    return s


def fmt_aea(rec) -> str:
    # AEA style is close to Chicago author-date but keeps the year after the author.
    return fmt_chicago(rec)


def bib_key(rec, index: int) -> str:
    first = (rec.get("authors") or ["anon"])[0]
    family = split_name(first)[0] or "anon"
    family = re.sub(r"[^A-Za-z0-9]", "", family) or "anon"
    return f"{family}{rec.get('year') or 'nd'}{rec.get('id') or index}".replace(" ", "")


def fmt_bibtex(rec, index=1) -> str:
    typ = {"J": "article", "M": "book", "D": "phdthesis", "C": "inproceedings",
           "R": "techreport", "EB": "misc"}.get((rec.get("type") or "J").upper(), "misc")
    fields = {
        "title": rec.get("title") or "",
        "author": " and ".join(rec.get("authors") or []),
        "year": rec.get("year") or "",
        "journal": rec.get("journal") or "",
        "volume": rec.get("volume") or "",
        "number": rec.get("issue") or "",
        "pages": pages(rec),
        "doi": clean_doi(rec.get("doi")),
        "publisher": rec.get("publisher") or "",
        "url": rec.get("url") or "",
    }
    body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields.items() if v)
    return f"@{typ}{{{bib_key(rec, index)},\n{body}\n}}"


def fmt_ris(rec) -> str:
    typ = {"J": "JOUR", "M": "BOOK", "D": "THES", "C": "CONF", "R": "RPRT",
           "EB": "ELEC"}.get((rec.get("type") or "J").upper(), "GEN")
    lines = [f"TY  - {typ}"]
    for a in rec.get("authors") or []:
        family, given = split_name(a)
        lines.append(f"AU  - {family}, {given}".rstrip(", "))
    lines += [
        f"TI  - {rec.get('title') or ''}",
        f"JO  - {rec.get('journal') or ''}",
        f"PY  - {rec.get('year') or ''}",
        f"VL  - {rec.get('volume') or ''}",
        f"IS  - {rec.get('issue') or ''}",
        f"SP  - {rec.get('first_page') or ''}",
        f"EP  - {rec.get('last_page') or ''}",
        f"DO  - {clean_doi(rec.get('doi'))}",
        f"UR  - {rec.get('url') or ''}",
        f"LA  - {'zh' if has_cjk(rec.get('title', '')) else 'en'}",
        "ER  - ",
    ]
    return "\n".join(x for x in lines if not x.endswith("  - ") or x.startswith("ER"))


STYLES = {"gbt7714": fmt_gbt, "apa": fmt_apa, "chicago": fmt_chicago,
          "aea": fmt_aea, "bibtex": fmt_bibtex}


def format_ref(rec: dict, style="gbt7714", index=1) -> str:
    style = style.lower()
    if style not in STYLES:
        raise ValueError(f"未知引用格式: {style}（可选 {', '.join(STYLES)}）")
    return STYLES[style](rec, index) if style == "bibtex" else STYLES[style](rec)


def check_record(rec) -> list[str]:
    missing = []
    for key, label in (("title", "题名"), ("authors", "作者"), ("year", "年份")):
        if not rec.get(key):
            missing.append(label)
    if (rec.get("type") or "J").upper() == "J" and not rec.get("journal"):
        missing.append("期刊")
    return missing


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="把 refs.json 格式化为指定引用样式")
    ap.add_argument("refs")
    ap.add_argument("--style", default="gbt7714",
                    choices=sorted(STYLES.keys()))
    ap.add_argument("--sort", choices=["none", "year", "author", "cited"], default="none")
    ap.add_argument("--json-out", help="另存带 citation 字段的 JSON")
    args = ap.parse_args(argv)

    data = json.loads(Path(args.refs).read_text(encoding="utf-8-sig"))
    items = data.get("items", data) if isinstance(data, dict) else data
    if args.sort == "year":
        items = sorted(items, key=lambda r: str(r.get("year") or ""))
    elif args.sort == "author":
        items = sorted(items, key=lambda r: (r.get("authors") or [""])[0])
    elif args.sort == "cited":
        items = sorted(items, key=lambda r: r.get("cited_by") or 0, reverse=True)

    out = []
    for i, rec in enumerate(items, 1):
        cite = format_ref(rec, args.style, i)
        rec = dict(rec)
        rec["citation"] = cite
        rec["missing_fields"] = check_record(rec)
        out.append(rec)
        print(f"[{i}] {cite}")
        if rec["missing_fields"]:
            print(f"     ! 缺少：{'、'.join(rec['missing_fields'])}，引用前须核实")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nJSON: {args.json_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
