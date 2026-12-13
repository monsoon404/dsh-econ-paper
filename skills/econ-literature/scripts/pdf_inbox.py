#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Organize a folder of manually downloaded PDFs and link them to refs.json.

CNKI/Wanfang paywalled PDFs must be downloaded by the user after login.  This
script takes over everything after that:

* SHA-256 de-duplication;
* metadata extraction from the PDF Info dictionary / XMP (no OCR);
* matching to ``refs.json`` by DOI or title similarity;
* safe renaming; a CSV manifest; optional back-fill of ``pdf_path``.

It never edits or deletes a PDF without ``--apply``.

Usage
-----
    python pdf_inbox.py pdf_inbox --refs refs.json
    python pdf_inbox.py pdf_inbox --refs refs.json --apply
    python pdf_inbox.py pdf_inbox --refs refs.json --apply --update-refs
"""
from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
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

PDF_STRING = re.compile(rb"/(Title|Author|Subject|Keywords|CreationDate|ModDate)\s*"
                        rb"\(((?:\\.|[^\\)])*)\)", re.S)
XMP_TITLE = re.compile(r"<dc:title>.*?<rdf:li[^>]*>(.*?)</rdf:li>", re.S | re.I)
XMP_CREATOR = re.compile(r"<dc:creator>.*?<rdf:li[^>]*>(.*?)</rdf:li>", re.S | re.I)
DOI_RE = re.compile(r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", re.I)
CJK = re.compile(r"[\u4e00-\u9fff]")


def pdf_unescape(raw: bytes) -> str:
    """Decode a PDF literal string, including UTF-16BE with BOM."""
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", "replace")
    out = bytearray()
    i = 0
    while i < len(raw):
        c = raw[i]
        if c == 0x5C and i + 1 < len(raw):
            nxt = raw[i + 1]
            mapping = {ord("n"): 10, ord("r"): 13, ord("t"): 9,
                       ord("b"): 8, ord("f"): 12, ord("("): 40, ord(")"): 41,
                       ord("\\"): 92}
            if nxt in mapping:
                out.append(mapping[nxt])
                i += 2
                continue
            m = re.match(rb"[0-7]{1,3}", raw[i + 1:i + 4])
            if m:
                out.append(int(m.group(0), 8) & 0xFF)
                i += 1 + len(m.group(0))
                continue
            i += 2
            continue
        out.append(c)
        i += 1
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return out.decode("latin-1", "replace")


def _parse_info_body(body: bytes) -> dict:
    meta = {}
    for key, raw in PDF_STRING.findall(body):
        name = key.decode("ascii").lower()
        val = re.sub(r"\s+", " ", pdf_unescape(raw)).strip()
        if val and name not in meta:
            meta[name] = val
    return meta


def pdf_metadata(data: bytes) -> dict:
    meta = {}
    # 1) Follow the trailer's /Info reference to the real document info dict.
    trailers = list(re.finditer(rb"/Info\s+(\d+)\s+(\d+)\s+R", data))
    if trailers:
        num = trailers[-1].group(1)
        obj = re.search(rb"(?m)^" + num + rb"\s+0\s+obj(.*?)endobj", data, re.S)
        if obj:
            meta.update(_parse_info_body(obj.group(1)))
    # 2) Fallback: an object that looks like an Info dict (not a page annotation).
    if not meta.get("title"):
        for m in re.finditer(rb"(\d+)\s+0\s+obj(.*?)endobj", data, re.S):
            body = m.group(2)
            if b"/Title" in body and any(k in body for k in
                                         (b"/Author", b"/Producer", b"/CreationDate")):
                meta.update(_parse_info_body(body))
                break
    # 3) XMP is often cleaner than the Info dict for modern PDFs.
    head = data[: 2_000_000].decode("latin-1", "replace")
    m = XMP_TITLE.search(head)
    if m:
        meta["title"] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m.group(1))).strip()
    m = XMP_CREATOR.search(head)
    if m:
        meta["author"] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m.group(1))).strip()
    m = DOI_RE.search(head)
    if m:
        meta["doi"] = m.group(1).rstrip(".")
    return meta


def optional_text(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""
    try:
        reader = PdfReader(str(path))
        return (reader.pages[0].extract_text() or "")[:4000]
    except Exception:
        return ""


def norm(s: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", (s or "").lower())


def match_ref(meta, refs, min_score=0.72) -> tuple[str, float]:
    doi = (meta.get("doi") or "").lower()
    if doi:
        for ref in refs:
            if (ref.get("doi") or "").lower() == doi:
                return str(ref.get("id")), 1.0
    title = meta.get("title") or ""
    if not title:
        return "", 0.0
    target = norm(title)
    best, score = "", 0.0
    for ref in refs:
        cand = norm(ref.get("title") or "")
        if not cand:
            continue
        ratio = difflib.SequenceMatcher(None, target, cand).ratio()
        if ratio > score:
            best, score = str(ref.get("id")), ratio
    return (best if score >= min_score else ""), round(score, 3)


def safe_filename(meta, fallback: str) -> str:
    title = meta.get("title") or ""
    author = (meta.get("author") or "").split(";")[0].split(",")[0].strip()
    if not title and not author:
        # No useful metadata: renaming would only add noise.
        return fallback + ".pdf" if not fallback.lower().endswith(".pdf") else fallback
    title = re.sub(r'[\\/:*?"<>|\r\n\t]', " ", title or fallback)
    title = re.sub(r"\s+", " ", title).strip()[:80]
    author = re.sub(r'[\\/:*?"<>|\s]', "", author)[:20]
    year = ""
    m = re.search(r"(19|20)\d{2}", meta.get("date") or meta.get("creationdate") or "")
    if m:
        year = m.group(0)
    parts = [p for p in (year, author, title) if p]
    return ("_".join(parts) or fallback)[:150] + ".pdf"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="整理手动下载的 PDF 并关联 refs.json")
    ap.add_argument("folder")
    ap.add_argument("--refs", help="refs.json（用于匹配）")
    ap.add_argument("--apply", action="store_true", help="实际重命名（默认只预览）")
    ap.add_argument("--update-refs", action="store_true", help="把 pdf_path 写回 refs")
    ap.add_argument("--manifest", help="CSV 清单路径")
    ap.add_argument("--min-score", type=float, default=0.72)
    args = ap.parse_args(argv)

    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"[FAIL] 目录不存在: {folder}", file=sys.stderr)
        return 2
    refs = []
    refs_data = None
    if args.refs:
        refs_data = json.loads(Path(args.refs).read_text(encoding="utf-8-sig"))
        refs = refs_data.get("items", refs_data) if isinstance(refs_data, dict) else refs_data
    by_id = {str(r.get("id")): r for r in refs}

    rows, seen, renamed = [], {}, 0
    for path in sorted(folder.glob("*.pdf")):
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        meta = pdf_metadata(data)
        text = optional_text(path)
        if text and not meta.get("doi"):
            m = DOI_RE.search(text)
            if m:
                meta["doi"] = m.group(1)
        if digest in seen:
            rows.append({"file": path.name, "sha256": digest[:12], "title": meta.get("title", ""),
                         "author": meta.get("author", ""), "doi": meta.get("doi", ""),
                         "ref_id": "", "score": "", "new_name": "",
                         "status": f"duplicate_of:{seen[digest]}"})
            continue
        seen[digest] = path.name
        rid, score = match_ref(meta, refs, args.min_score)
        if not rid and not meta.get("title"):
            # Let a descriptive filename participate in title matching.
            pseudo = {"title": re.sub(r"[_\-]+", " ", path.stem), "doi": meta.get("doi", "")}
            rid, score = match_ref(pseudo, refs, args.min_score)
        new_name = safe_filename(meta, path.stem)
        status = "matched" if rid else "unmatched"
        if score and score < args.min_score:
            status = "weak_match"
        if args.apply and new_name != path.name:
            target = path.with_name(new_name)
            if target.exists() and target.resolve() != path.resolve():
                new_name = f"{path.stem}_{digest[:6]}.pdf"
                target = path.with_name(new_name)
            path.rename(target)
            renamed += 1
            if rid and rid in by_id:
                by_id[rid]["pdf_path"] = str(target)
        elif rid and rid in by_id:
            by_id[rid]["pdf_path"] = str(path)
        rows.append({"file": path.name, "sha256": digest[:12],
                     "title": meta.get("title", ""), "author": meta.get("author", ""),
                     "doi": meta.get("doi", ""), "ref_id": rid, "score": score,
                     "new_name": new_name if new_name != path.name else "",
                     "status": status})
        print(f"  {path.name} -> {rid or '未匹配'} ({score})")

    manifest = Path(args.manifest) if args.manifest else folder / "pdf_manifest.csv"
    with manifest.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["file", "sha256", "title", "author", "doi",
                                          "ref_id", "score", "new_name", "status"])
        w.writeheader()
        w.writerows(rows)
    if args.update_refs and refs_data is not None:
        if isinstance(refs_data, dict):
            refs_data["items"] = refs
        Path(args.refs).write_text(json.dumps(refs_data, ensure_ascii=False, indent=2),
                                   encoding="utf-8")

    matched = sum(1 for r in rows if r["ref_id"])
    print(f"\n{len(rows)} 个 PDF：匹配 {matched}，"
          f"{'已重命名 ' + str(renamed) if args.apply else '预览模式（加 --apply 重命名）'}")
    print(f"清单: {manifest}")
    if not args.apply:
        print("提示: 加 --apply 执行重命名；重命名前请先看清单。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
