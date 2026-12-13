#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Search economics literature through free, login-free APIs and emit citations.

Sources
-------
OpenAlex (api.openalex.org)   primary; broad coverage of Chinese economics
                              journals, abstracts, citation counts, OA links.
Crossref (api.crossref.org)    authoritative DOI metadata; no key required.
Semantic Scholar (optional)    can be rate-limited (HTTP 429); used only when
                              explicitly requested or a key is supplied.

CNKI / Wanfang / Web of Science are **not** searchable programmatically: no
public API, JS-rendered pages, institutional login.  Export the records from
the vendor site and use ``refs_import.py``; do not retry scraping.

Usage
-----
    python lit_search.py "服务型制造 全要素生产率" --limit 8
    python lit_search.py "servitization productivity" --source both --format apa
    python lit_search.py --title "Servitization of business" --json refs.json
    python lit_search.py --doi 10.1016/0263-2373(88)90005-1 --format gbt7714

Environment
-----------
    CROSSREF_MAILTO / ECON_EMAIL   your email (polite pool; strongly recommended)
    OPENALEX_API_KEY               optional, avoids the shared free daily budget
    S2_API_KEY                     optional, for Semantic Scholar
"""
from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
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
import econ_config  # noqa: E402

UA = "econ-literature/2.0 (academic research; mailto:%s)"
OPENALEX = "https://api.openalex.org/works"
CROSSREF = "https://api.crossref.org/works"
S2 = "https://api.semanticscholar.org/graph/v1/paper/search"
CJK = re.compile(r"[\u4e00-\u9fff]")


def email() -> str:
    return econ_config.email()


def norm_title(t: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", (t or "").lower())


def http_json(url: str, headers=None, timeout=30, retries=2):
    h = {"User-Agent": UA % (email() or "anonymous"), "Accept": "application/json"}
    if headers:
        h.update(headers)
    last = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h),
                                        timeout=timeout,
                                        context=ssl.create_default_context()) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read(300).decode("utf-8", "replace")
            last = (exc.code, body)
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {exc.code}: {body[:160]}") from None
        except Exception as exc:
            last = exc
            if attempt < retries:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise RuntimeError(f"{type(exc).__name__}: {exc}") from None
    raise RuntimeError(str(last))


def abstract_openalex(inv) -> str:
    if not inv:
        return ""
    pairs = []
    for word, positions in inv.items():
        for p in positions:
            pairs.append((p, word))
    return " ".join(w for _, w in sorted(pairs))


def norm_openalex(w) -> dict:
    src = ((w.get("primary_location") or {}).get("source") or {})
    authors, seen = [], set()
    for a in w.get("authorships") or []:
        au = a.get("author") or {}
        aid = au.get("id")
        name = au.get("display_name") or a.get("raw_author_name") or ""
        if name and aid not in seen:
            seen.add(aid)
            authors.append(name)
    biblio = w.get("biblio") or {}
    oa = w.get("best_oa_location") or {}
    if not oa.get("pdf_url"):
        for loc in w.get("locations") or []:
            if loc.get("pdf_url"):
                oa = loc
                break
    return {
        "type": cite_format.TYPE_MAP.get(w.get("type") or "", "J"),
        "title": w.get("title") or w.get("display_name") or "",
        "authors": authors,
        "year": w.get("publication_year"),
        "journal": src.get("display_name") or "",
        "volume": biblio.get("volume"),
        "issue": biblio.get("issue"),
        "first_page": biblio.get("first_page"),
        "last_page": biblio.get("last_page"),
        "doi": cite_format.clean_doi(w.get("doi")),
        "language": (w.get("language") or "").lower(),
        "cited_by": w.get("cited_by_count") or 0,
        "abstract": abstract_openalex(w.get("abstract_inverted_index")),
        "oa_url": oa.get("pdf_url") or oa.get("landing_page_url") or "",
        "oa_status": w.get("open_access", {}).get("oa_status") or "",
        "url": w.get("id") or w.get("doi") or "",
        "source": "OpenAlex",
        "needs_review": False,
        "verified": False,
    }


def openalex_search(query="", title="", doi="", limit=8, lang=None,
                    year_from=None, year_to=None, oa_only=False,
                    min_cited=0, sort=None) -> list[dict]:
    key = econ_config.get("openalex_api_key", ("OPENALEX_API_KEY",))
    params = {}
    if key:
        params["api_key"] = key
    if email():
        params["mailto"] = email()
    if doi:
        url = f"{OPENALEX}/https://doi.org/{urllib.parse.quote(doi, safe='')}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        return [norm_openalex(http_json(url))]
    filters = []
    if title:
        filters.append("title.search:" + title.replace(",", " "))
    if lang:
        filters.append(f"language:{lang}")
    if year_from:
        filters.append(f"from_publication_date:{year_from}-01-01")
    if year_to:
        filters.append(f"to_publication_date:{year_to}-12-31")
    if oa_only:
        filters.append("is_oa:true")
    if min_cited:
        filters.append(f"cited_by_count:>{min_cited}")
    params.update({"per-page": str(min(max(limit, 1), 200)), "filter": ",".join(filters)})
    if not filters:
        params.pop("filter")
    if query and not title:
        params["search"] = query
    if sort:
        params["sort"] = {"cited": "cited_by_count:desc",
                          "year": "publication_date:desc"}.get(sort, sort)
    url = OPENALEX + "?" + urllib.parse.urlencode(params, safe=":,")
    data = http_json(url)
    return [norm_openalex(w) for w in data.get("results") or []]


def norm_crossref(it) -> dict:
    authors = []
    for a in it.get("author") or []:
        name = " ".join(x for x in (a.get("family"), a.get("given")) if x)
        if name:
            authors.append(name)
    date = (it.get("issued", {}).get("date-parts") or [[None]])[0]
    page = it.get("page") or ""
    fp, _, lp = page.partition("-")
    abstract = re.sub(r"<[^>]+>", " ", it.get("abstract") or "")
    abstract = re.sub(r"\s+", " ", abstract).strip()
    return {
        "type": cite_format.TYPE_MAP.get(it.get("type") or "", "J"),
        "title": (it.get("title") or [""])[0],
        "authors": authors,
        "year": date[0] if date else None,
        "journal": (it.get("container-title") or [""])[0],
        "volume": it.get("volume"),
        "issue": it.get("issue"),
        "first_page": fp or None,
        "last_page": lp or None,
        "doi": cite_format.clean_doi(it.get("DOI")),
        "language": (it.get("language") or "").lower(),
        "cited_by": it.get("is-referenced-by-count") or 0,
        "abstract": abstract,
        "oa_url": (it.get("link") or [{}])[0].get("URL", "") if it.get("link") else "",
        "oa_status": "",
        "url": it.get("URL") or "",
        "source": "Crossref",
        "needs_review": False,
        "verified": False,
    }


def crossref_search(query="", title="", doi="", limit=8, year_from=None,
                    year_to=None, oa_only=False, min_cited=0, sort=None) -> list[dict]:
    if doi:
        url = f"{CROSSREF}/{urllib.parse.quote(doi, safe='')}"
        if email():
            url += "?mailto=" + urllib.parse.quote(email())
        return [norm_crossref(http_json(url)["message"])]
    params = {"rows": str(min(max(limit, 1), 200))}
    if email():
        params["mailto"] = email()
    if title:
        params["query.bibliographic"] = title
    else:
        params["query.bibliographic"] = query
    filters = ["type:journal-article"]
    if year_from:
        filters.append(f"from-pub-date:{year_from}-01-01")
    if year_to:
        filters.append(f"until-pub-date:{year_to}-12-31")
    params["filter"] = ",".join(filters)
    if sort in ("cited", "year"):
        params["sort"] = {"cited": "is-referenced-by-count",
                          "year": "published"}[sort]
        params["order"] = "desc"
    url = CROSSREF + "?" + urllib.parse.urlencode(params, safe=":,")
    data = http_json(url)
    return [norm_crossref(it) for it in (data.get("message", {}).get("items") or [])]


def s2_search(query, limit=8, year_from=None, year_to=None) -> list[dict]:
    key = econ_config.get("s2_api_key", ("S2_API_KEY",))
    params = {
        "query": query, "limit": str(min(limit, 100)),
        "fields": "title,authors,year,venue,journal,externalIds,abstract,"
                  "citationCount,openAccessPdf,publicationTypes,url",
    }
    if key:
        params["x-api-key"] = key  # accepted via header below if present
    headers = {"x-api-key": key} if key else {}
    url = S2 + "?" + urllib.parse.urlencode(params)
    data = http_json(url, headers=headers, retries=1)
    out = []
    for p in data.get("data") or []:
        ext = p.get("externalIds") or {}
        journal = (p.get("journal") or {}).get("name") or p.get("venue") or ""
        out.append({
            "type": "J",
            "title": p.get("title") or "",
            "authors": [a.get("name") for a in p.get("authors") or [] if a.get("name")],
            "year": p.get("year"),
            "journal": journal,
            "volume": None, "issue": None,
            "first_page": None, "last_page": None,
            "doi": cite_format.clean_doi(ext.get("DOI")),
            "language": "",
            "cited_by": p.get("citationCount") or 0,
            "abstract": p.get("abstract") or "",
            "oa_url": (p.get("openAccessPdf") or {}).get("url", ""),
            "oa_status": "",
            "url": p.get("url") or "",
            "source": "SemanticScholar",
            "needs_review": False,
            "verified": False,
        })
    return out


def merge_records(records: list[dict]) -> list[dict]:
    """De-duplicate by DOI, then by normalized title+year; merge field gaps."""
    merged: dict[str, dict] = {}
    order: list[str] = []
    for rec in records:
        if not rec.get("title"):
            continue
        key = ("doi:" + rec["doi"].lower()) if rec.get("doi") else \
            ("t:" + norm_title(rec["title"]) + "|" + str(rec.get("year") or ""))
        if key not in merged:
            merged[key] = dict(rec)
            order.append(key)
            continue
        base = merged[key]
        for field in ("journal", "volume", "issue", "first_page", "last_page",
                      "doi", "year", "abstract", "oa_url"):
            if not base.get(field) and rec.get(field):
                base[field] = rec[field]
        if rec.get("cited_by", 0) > base.get("cited_by", 0):
            base["cited_by"] = rec["cited_by"]
        if len(rec.get("authors") or []) > len(base.get("authors") or []):
            base["authors"] = rec["authors"]
        base["source"] = "+".join(sorted(set((base.get("source") or "").split("+")) |
                                        {rec.get("source") or ""}))
    return [merged[k] for k in order]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="免登录检索经济学文献并生成规范引用")
    ap.add_argument("query", nargs="?", default="", help="检索词")
    ap.add_argument("--title", help="按题名检索")
    ap.add_argument("--doi", help="按 DOI 精确检索")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--source", default="auto",
                    choices=["auto", "openalex", "crossref", "both", "s2"])
    ap.add_argument("--lang", choices=["zh", "en"], help="限定语言（仅 OpenAlex）")
    ap.add_argument("--year-from", type=int)
    ap.add_argument("--year-to", type=int)
    ap.add_argument("--oa-only", action="store_true", help="只要开放获取")
    ap.add_argument("--min-cited", type=int, default=0)
    ap.add_argument("--sort", choices=["relevance", "cited", "year"], default="relevance")
    ap.add_argument("--format", default="gbt7714",
                    choices=["gbt7714", "apa", "chicago", "aea", "bibtex"])
    ap.add_argument("--json", help="保存 refs.json（结构化记录）")
    ap.add_argument("--bib", help="保存 BibTeX")
    ap.add_argument("--ris", help="保存 RIS")
    args = ap.parse_args(argv)

    if not (args.query or args.title or args.doi):
        ap.error("需要检索词，或 --title / --doi")

    errors = []
    records = []
    sources = args.source
    if sources == "auto":
        sources = "openalex"

    def run(name, fn):
        try:
            got = fn()
            records.extend(got)
            return len(got)
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            return 0

    if sources in ("openalex", "both"):
        n = run("OpenAlex", lambda: openalex_search(
            args.query, args.title or "", args.doi or "", args.limit, args.lang,
            args.year_from, args.year_to, args.oa_only, args.min_cited,
            None if args.sort == "relevance" else args.sort))
        if n == 0 and sources == "openalex":
            errors.append("OpenAlex 无结果或不可用；可用 --source crossref 重试")
    if sources in ("crossref", "both") or (sources == "openalex" and not records):
        run("Crossref", lambda: crossref_search(
            args.query, args.title or "", args.doi or "", args.limit,
            args.year_from, args.year_to, args.oa_only, args.min_cited,
            None if args.sort == "relevance" else args.sort))
    if sources == "s2":
        run("SemanticScholar", lambda: s2_search(args.query or args.title, args.limit,
                                                args.year_from, args.year_to))

    records = merge_records(records)
    if args.min_cited:
        records = [r for r in records if (r.get("cited_by") or 0) >= args.min_cited]
    if args.oa_only:
        records = [r for r in records if r.get("oa_url")]
    if args.sort == "cited":
        records.sort(key=lambda r: r.get("cited_by") or 0, reverse=True)
    elif args.sort == "year":
        records.sort(key=lambda r: str(r.get("year") or ""), reverse=True)
    records = records[: args.limit]

    if not records:
        print("未检索到结果。", file=sys.stderr)
        for e in errors:
            print("  " + e, file=sys.stderr)
        if any("403" in e or "429" in e for e in errors):
            print("提示: OpenAlex 免费额度可能已用尽；设置 OPENALEX_API_KEY，"
                  "或改用 --source crossref。", file=sys.stderr)
        return 1

    for i, rec in enumerate(records, 1):
        rec["id"] = str(i)
        rec["citation"] = cite_format.format_ref(rec, args.format, i)
        rec["missing_fields"] = cite_format.check_record(rec)
        rec["needs_review"] = bool(rec["missing_fields"])
        flag = "中" if CJK.search(rec.get("title") or "") else "EN"
        oa = " OA" if rec.get("oa_url") else ""
        print(f"[{i}] ({flag}{oa} | 被引 {rec.get('cited_by', 0)} | {rec.get('source')}) "
              f"{rec['citation']}")
        if rec["missing_fields"]:
            print(f"     ! 缺少：{'、'.join(rec['missing_fields'])}，引用前须核实")

    notes = []
    incomplete = [r for r in records if r["missing_fields"]]
    if incomplete:
        notes.append(f"{len(incomplete)} 条题录不全（编号 "
                     f"{', '.join(r['id'] for r in incomplete)}），不得直接进参考文献表。")
    if any(CJK.search(r.get("title") or "") and not r.get("cited_by") for r in records):
        notes.append("OpenAlex 对中文期刊被引覆盖不全，'被引 0' 不代表无人引用；"
                     "不要用 --min-cited 过滤中文结果。")
    if errors:
        notes.append("部分数据源失败: " + "; ".join(errors))
    if notes:
        print()
        for n in notes:
            print("注意: " + n)

    payload = {
        "schema": "econ-refs/1",
        "query": args.query or args.title or args.doi,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "items": records,
    }
    if args.json:
        Path(args.json).write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
        print(f"\nJSON: {args.json}")
    if args.bib:
        Path(args.bib).write_text(
            "\n\n".join(cite_format.fmt_bibtex(r, i) for i, r in enumerate(records, 1)),
            encoding="utf-8")
        print(f"BibTeX: {args.bib}")
    if args.ris:
        Path(args.ris).write_text(
            "\n\n".join(cite_format.fmt_ris(r) for r in records), encoding="utf-8")
        print(f"RIS: {args.ris}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
