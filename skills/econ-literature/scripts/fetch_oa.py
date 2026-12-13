#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Download legal open-access PDFs for records that have a DOI.

This is the honest answer to "can you download the full text?":

* **Open access** (Unpaywall / OpenAlex / arXiv) — yes, automatically, and the
  publisher's licence is recorded.
* **CNKI / Wanfang / Web of Science paywalled PDFs** — no.  Those require an
  institutional login and are protected by subscription terms.  Export the
  citation, download the PDF manually in the browser, then run
  ``pdf_inbox.py`` to name and link it.

A free Unpaywall email address is required by their API terms.  Set
``UNPAYWALL_EMAIL`` (or ``ECON_EMAIL``) or pass ``--email``.

Usage
-----
    python fetch_oa.py refs.json --outdir literature/pdf --report oa.csv
    python fetch_oa.py refs.json --dry-run          # show what is available
    python fetch_oa.py refs.json --email me@uni.edu.cn --update-refs
"""
from __future__ import annotations

import argparse
import csv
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import econ_config  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
UNPAYWALL = "https://api.unpaywall.org/v2/{doi}?email={email}"
OPENALEX = "https://api.openalex.org/works/https://doi.org/{doi}"
MAX_MB = 60


def email_or_fail(explicit=None) -> str:
    value = explicit or econ_config.email()
    if not value:
        print("[FAIL] Unpaywall 需要一个真实邮箱（使用条款要求）。\n"
              "  在 ~/.dsh/econ-skills.json 写 {\"email\": \"you@example.edu.cn\"}，\n"
              "  或设置环境变量 UNPAYWALL_EMAIL，或用 --email；"
              "也可改用 --source openalex / 对 arXiv DOI 直接下载。", file=sys.stderr)
        raise SystemExit(2)
    return value.strip()


def http_json(url, timeout=30, retries=1):
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout,
                                        context=ssl.create_default_context()) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read(300).decode("utf-8", "replace")
            last = f"HTTP {exc.code}: {body[:160]}"
            if exc.code in (429, 500, 502, 503) and attempt < retries:
                time.sleep(2)
                continue
            raise RuntimeError(last) from None
        except Exception as exc:
            last = f"{type(exc).__name__}: {exc}"
            if attempt < retries:
                time.sleep(2)
                continue
            raise RuntimeError(last) from None
    raise RuntimeError(str(last))


def unpaywall(doi: str, email: str) -> dict | None:
    url = UNPAYWALL.format(doi=urllib.parse.quote(doi, safe=""), email=urllib.parse.quote(email))
    try:
        data = http_json(url)
    except RuntimeError as exc:
        if "422" in str(exc):
            raise RuntimeError("Unpaywall 拒绝邮箱；请使用真实机构/个人邮箱。") from None
        if "404" in str(exc):
            return None
        raise
    best = data.get("best_oa_location") or {}
    locs = data.get("oa_locations") or []
    pdf = best.get("url_for_pdf") or ""
    if not pdf:
        for loc in locs:
            if loc.get("url_for_pdf"):
                pdf = loc["url_for_pdf"]
                best = loc
                break
    return {
        "is_oa": bool(data.get("is_oa")),
        "pdf_url": pdf,
        "landing": best.get("url") or data.get("doi_url") or "",
        "host_type": best.get("host_type") or "",
        "version": best.get("version") or "",
        "license": best.get("license") or "",
        "source": "Unpaywall",
    }


def openalex_oa(doi: str) -> dict | None:
    try:
        data = http_json(OPENALEX.format(doi=urllib.parse.quote(doi, safe="")))
    except RuntimeError:
        return None
    best = data.get("best_oa_location") or {}
    if not best.get("pdf_url"):
        return None
    return {
        "is_oa": True, "pdf_url": best.get("pdf_url"),
        "landing": best.get("landing_page_url") or "",
        "host_type": best.get("host_type") or "", "version": best.get("version") or "",
        "license": best.get("license") or "", "source": "OpenAlex",
    }


def arxiv_pdf(doi: str) -> str:
    m = re.match(r"10\.48550/arxiv\.(.+)$", doi, re.I)
    return f"https://arxiv.org/pdf/{m.group(1)}" if m else ""


def safe_name(rec, doi: str) -> str:
    first = (rec.get("authors") or ["anon"])[0]
    family = re.split(r"[, ]", first.strip())[0] or "anon"
    family = re.sub(r'[\\/:*?"<>|\s]', "_", family)[:30]
    year = rec.get("year") or "nd"
    rid = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]", "", str(rec.get("id") or ""))[:12] or "ref"
    return f"{rid}_{family}_{year}.pdf"


def download(url: str, path: Path, max_mb=MAX_MB) -> tuple[bool, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/pdf,*/*"})
    try:
        with urllib.request.urlopen(req, timeout=90,
                                    context=ssl.create_default_context()) as r:
            ctype = (r.headers.get("Content-Type") or "").lower()
            data = r.read(max_mb * 1024 * 1024 + 1)
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"
    if len(data) > max_mb * 1024 * 1024:
        return False, f"文件超过 {max_mb}MB，已拒绝"
    if not data.startswith(b"%PDF"):
        return False, f"返回的不是 PDF（Content-Type={ctype or '未知'}）"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True, f"{len(data) / 1024 / 1024:.1f}MB"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="下载开放获取（OA）PDF，不绕过付费墙")
    ap.add_argument("refs", help="refs.json")
    ap.add_argument("--outdir", default="pdf", help="PDF 保存目录")
    ap.add_argument("--report", help="CSV 报告路径")
    ap.add_argument("--email", help="Unpaywall 邮箱（也可用环境变量）")
    ap.add_argument("--dry-run", action="store_true", help="只查询 OA 状态，不下载")
    ap.add_argument("--limit", type=int, default=0, help="最多处理 N 条（0=全部）")
    ap.add_argument("--source", default="auto", choices=["auto", "unpaywall", "openalex"],
                    help="OA 查询源；openalex 不需要邮箱")
    ap.add_argument("--update-refs", action="store_true",
                    help="把 pdf_path/oa_url 写回 refs.json")
    ap.add_argument("--max-mb", type=int, default=MAX_MB)
    args = ap.parse_args(argv)

    data = json.loads(Path(args.refs).read_text(encoding="utf-8-sig"))
    items = data.get("items", data) if isinstance(data, dict) else data
    if args.limit:
        items = items[: args.limit]
    email = (args.email or econ_config.email())
    if args.source == "unpaywall" and not email:
        email = email_or_fail(args.email)
    outdir = Path(args.outdir)

    rows = []
    for rec in items:
        doi = rec.get("doi") or ""
        rid = rec.get("id") or ""
        if not doi:
            rows.append({"id": rid, "doi": "", "status": "no_doi", "source": "",
                         "license": "", "path": "", "url": "",
                         "note": "无 DOI；CNKI 等中文库请手动下载后放入 pdf_inbox/"})
            print(f"[{rid}] 无 DOI，跳过（手动下载）")
            continue
        info = None
        error = ""
        if arxiv_pdf(doi) and args.source in ("auto", "openalex"):
            info = {"is_oa": True, "pdf_url": arxiv_pdf(doi), "source": "arXiv",
                    "license": "arXiv", "host_type": "repository"}
        elif args.source == "openalex" or not email:
            info = openalex_oa(doi)
        else:
            try:
                info = unpaywall(doi, email)
            except RuntimeError as exc:
                error = str(exc)
        if not info or not info.get("pdf_url"):
            alt = openalex_oa(doi)
            if alt:
                info = alt
            elif not info:
                info = {"is_oa": False, "pdf_url": ""}
        pdf_url = (info or {}).get("pdf_url") or arxiv_pdf(doi)
        if not pdf_url:
            status = "no_oa" if not error else "error"
            rows.append({"id": rid, "doi": doi, "status": status, "source": "",
                         "license": "", "path": "", "url": "",
                         "note": error or "出版商未提供开放获取版本；请人工获取"})
            print(f"[{rid}] {status}: {error or '无 OA 版本'}")
            continue
        filename = safe_name(rec, doi)
        target = outdir / filename
        if args.dry_run:
            rows.append({"id": rid, "doi": doi, "status": "oa_available",
                         "source": (info or {}).get("source", "arXiv"),
                         "license": (info or {}).get("license", ""),
                         "path": "", "url": pdf_url, "note": "dry-run，未下载"})
            print(f"[{rid}] OA 可用: {pdf_url}")
            continue
        ok, note = download(pdf_url, target, args.max_mb)
        rec["oa_url"] = pdf_url
        rec["oa_status"] = (info or {}).get("host_type") or ""
        rec["license"] = (info or {}).get("license") or ""
        if ok:
            rec["pdf_path"] = str(target)
            rows.append({"id": rid, "doi": doi, "status": "downloaded",
                         "source": (info or {}).get("source", "arXiv"),
                         "license": (info or {}).get("license", ""),
                         "path": str(target), "url": pdf_url, "note": note})
            print(f"[{rid}] 已下载 {target.name}（{note}）")
        else:
            rows.append({"id": rid, "doi": doi, "status": "download_failed",
                         "source": (info or {}).get("source", ""),
                         "license": (info or {}).get("license", ""),
                         "path": "", "url": pdf_url, "note": note})
            print(f"[{rid}] 下载失败: {note}")

    report = Path(args.report) if args.report else outdir / "oa_report.csv"
    report.parent.mkdir(parents=True, exist_ok=True)
    with report.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["id", "doi", "status", "source",
                                          "license", "path", "url", "note"])
        w.writeheader()
        w.writerows(rows)
    if args.update_refs:
        if isinstance(data, dict):
            data["items"] = items
        Path(args.refs).write_text(json.dumps(data, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print(f"\n汇总: " + "，".join(f"{k}={v}" for k, v in sorted(counts.items())))
    print(f"报告: {report}")
    print("说明: 只下载出版商/仓库的开放获取版本；未绕过任何付费墙。")
    return 0 if any(r["status"] in ("downloaded", "oa_available") for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
