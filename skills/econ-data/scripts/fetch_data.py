#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fetch macro data from sources that actually work from a normal network.

Tested 2026-12 from a mainland-China network:

  World Bank API      works, no login, no key
  FRED API            works only with a free API key; the bare CSV endpoint
                      often times out from China
  NBS data portal     the old ``easyquery.htm`` API is blocked by a WAF
                      (HTTP 403, reason "UrlACL"); the site is a JS SPA with no
                      public API.  Do not burn time retrying: download the
                      Excel from the page and use ``import_exports.py``.
  IMF / OECD          frequently 403 / 406 from this network

The NBS and FRED branches are kept so the script works in environments where
they are reachable, but they fail loudly with a concrete workaround rather
than pretending to succeed.

Usage
-----
    python fetch_data.py --source wb --indicator gdp --countries CHN,USA --start 2000
    python fetch_data.py --source wb --indicator NY.GDP.PCAP.CD --countries CHN --out gdp.csv
    python fetch_data.py --source probe

Requires only the standard library.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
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

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
WB = "https://api.worldbank.org/v2"
NBS = "https://data.stats.gov.cn/easyquery.htm"
FRED = "https://api.stlouisfed.org/fred/series/observations"

WB_ALIASES = {
    "gdp": ("NY.GDP.MKTP.CD", "GDP（现价美元）", "current US$"),
    "gdp_pc": ("NY.GDP.PCAP.CD", "人均 GDP（现价美元）", "current US$"),
    "gdp_growth": ("NY.GDP.MKTP.KD.ZG", "GDP 增长率", "%"),
    "pop": ("SP.POP.TOTL", "总人口", "人"),
    "inflation": ("FP.CPI.TOTL.ZG", "通货膨胀率（CPI）", "%"),
    "fdi": ("BX.KLT.DINV.CD.WD", "外商直接投资净流入", "current US$"),
    "trade": ("NE.TRD.GNFS.ZS", "贸易占 GDP 比重", "%"),
    "rd": ("GB.XPD.RSDV.GD.ZS", "研发支出占 GDP 比重", "%"),
    "co2": ("EN.ATM.CO2E.PC", "人均 CO2 排放", "metric tons"),
    "urban": ("SP.URB.TOTL.IN.ZS", "城镇化率", "%"),
    "industry": ("NV.IND.TOTL.ZS", "工业增加值占 GDP 比重", "%"),
    "services": ("NV.SRV.TOTL.ZS", "服务业增加值占 GDP 比重", "%"),
}


def http_json(url: str, timeout=30, retries=2):
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={
            "User-Agent": UA, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout,
                                        context=ssl.create_default_context()) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise
        except Exception as exc:
            last = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise
    raise last  # pragma: no cover


def wb_fetch(indicator: str, countries: list[str], start: int, end: int):
    code, name, unit = WB_ALIASES.get(indicator, (indicator, indicator, ""))
    rows = []
    for country in countries:
        url = (f"{WB}/country/{urllib.parse.quote(country)}/indicator/{code}"
               f"?format=json&per_page=20000&date={start}:{end}")
        status, data = http_json(url)
        if not isinstance(data, list) or len(data) < 2 or data[1] is None:
            print(f"[WARN] World Bank 无数据: {country} {code}", file=sys.stderr)
            continue
        for item in data[1]:
            rows.append({
                "source": "WorldBank", "indicator_code": code, "indicator_name": name,
                "country": country, "year": item.get("date"),
                "value": item.get("value"), "unit": unit,
                "retrieved_at": datetime.now().isoformat(timespec="seconds"),
                "url": url,
            })
    return rows


def nbs_fetch(indicator: str, start: int, end: int):
    """Attempt the legacy NBS API; explain the WAF block precisely on failure."""
    params = {
        "m": "QueryData", "dbcode": "hgnd", "rowcode": "zb", "colcode": "sj",
        "wds": "[]", "dfwds": json.dumps([{"wdcode": "zb", "valuecode": indicator}]),
        "k1": str(int(time.time() * 1000)),
    }
    url = NBS + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Referer": "https://data.stats.gov.cn/easyquery.htm?cn=C01",
        "X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read(500).decode("utf-8", "replace")
        if "UrlACL" in body or exc.code == 403:
            raise RuntimeError(
                "国家统计局 easyquery 接口返回 403（WAF 规则 UrlACL）。"
                "这不是脚本参数问题：该接口在当前网络被站点级拦截，"
                "重试/换 UA 均无效。请在国家数据页面手动检索后导出 Excel，"
                "再用 import_exports.py --format nbs 转换，或改用 World Bank 指标。") from None
        raise
    nodes = (data.get("returndata") or {}).get("datanodes") or []
    rows = []
    for node in nodes:
        code = (node.get("code") or "").split("_")
        year = code[-1] if code else ""
        try:
            year_int = int(year)
        except ValueError:
            continue
        if not (start <= year_int <= end):
            continue
        rows.append({
            "source": "NBS", "indicator_code": indicator, "indicator_name": indicator,
            "country": "CHN", "year": str(year_int),
            "value": (node.get("data") or {}).get("data"),
            "unit": "", "retrieved_at": datetime.now().isoformat(timespec="seconds"),
            "url": url,
        })
    return rows


def _config_value(key: str, env_name: str) -> str:
    val = os.environ.get(env_name, "").strip()
    if val:
        return val
    for path in (Path.home() / ".dsh" / "econ-skills.json",
                 Path.home() / ".econ-skills.json"):
        try:
            if path.is_file():
                return str(json.loads(path.read_text(encoding="utf-8-sig")).get(key) or "").strip()
        except (OSError, json.JSONDecodeError):
            continue
    return ""


def fred_fetch(series: str, start: int, end: int):
    key = _config_value("fred_api_key", "FRED_API_KEY")
    if not key:
        raise RuntimeError(
            "FRED 需要免费 API key（https://fredaccount.stlouisfed.org/apikeys）。"
            "设置环境变量 FRED_API_KEY 后重试；没有 key 时请改用 --source wb。")
    url = (f"{FRED}?series_id={urllib.parse.quote(series)}&api_key={key}"
           f"&file_type=json&observation_start={start}-01-01&observation_end={end}-12-31")
    try:
        status, data = http_json(url)
    except Exception as exc:
        raise RuntimeError(
            f"FRED 请求失败（{type(exc).__name__}）。该域名在中国大陆常超时；"
            "请设置代理/改用 World Bank，或在能访问 FRED 的网络重试。") from None
    rows = []
    for obs in data.get("observations", []):
        if obs.get("value") in (".", "", None):
            continue
        rows.append({
            "source": "FRED", "indicator_code": series, "indicator_name": series,
            "country": "USA", "year": (obs.get("date") or "")[:4],
            "value": obs.get("value"), "unit": "",
            "retrieved_at": datetime.now().isoformat(timespec="seconds"), "url": url,
        })
    return rows


def probe():
    targets = [
        ("World Bank", f"{WB}/country/CHN/indicator/NY.GDP.MKTP.CD?format=json&per_page=1"),
        ("NBS easyquery", NBS + "?m=QueryData&dbcode=hgnd&rowcode=zb&colcode=sj&wds=%5B%5D&dfwds=%5B%5D"),
        ("FRED", "https://fred.stlouisfed.org/graph/fredgraph.csv?id=GDP"),
        ("OpenAlex", "https://api.openalex.org/works?per-page=1"),
        ("Crossref", "https://api.crossref.org/works?rows=1"),
        ("CNKI", "https://www.cnki.net/"),
        ("CSMAR", "https://data.csmar.com/"),
        ("Wind", "https://www.winds.com.cn/"),
    ]
    print(f"网络连通性探测（{datetime.now().isoformat(timespec='seconds')}）")
    print(f"{'source':<16} {'status':<8} {'sec':>6}  note")
    for name, url in targets:
        started = time.time()
        note = ""
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=15) as r:
                status = str(r.status)
                body = r.read(400).decode("utf-8", "replace")
            if "UrlACL" in body:
                note = "WAF UrlACL 拦截"
            elif len(body) < 4000 and "<div id=\"app\"" in body:
                note = "JS 空壳，需浏览器"
            else:
                note = body[:40].replace("\n", " ")
        except urllib.error.HTTPError as exc:
            status = str(exc.code)
            body = exc.read(300).decode("utf-8", "replace")
            note = "WAF UrlACL" if "UrlACL" in body else body[:40].replace("\n", " ")
        except Exception as exc:
            status = "ERR"
            note = type(exc).__name__
        print(f"{name:<16} {status:<8} {time.time() - started:>6.1f}  {note}")


def write_rows(rows, out: Path):
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = ["source", "indicator_code", "indicator_name", "country",
              "year", "value", "unit", "retrieved_at", "url"]
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="抓取宏观数据（World Bank 稳定可用）")
    ap.add_argument("--source", default="wb", choices=["wb", "nbs", "fred", "probe"])
    ap.add_argument("--indicator", default="gdp",
                    help="WB 指标代码或别名（gdp/gdp_pc/pop/inflation/fdi/trade/rd/co2/urban）")
    ap.add_argument("--countries", default="CHN", help="ISO3，逗号分隔，如 CHN,USA")
    ap.add_argument("--start", type=int, default=2000)
    ap.add_argument("--end", type=int, default=2024)
    ap.add_argument("--out", help="输出 CSV")
    ap.add_argument("--json", help="另存 JSON")
    args = ap.parse_args(argv)

    if args.source == "probe":
        probe()
        return 0
    countries = [c.strip().upper() for c in args.countries.split(",") if c.strip()]
    try:
        if args.source == "wb":
            rows = wb_fetch(args.indicator, countries, args.start, args.end)
        elif args.source == "nbs":
            rows = nbs_fetch(args.indicator, args.start, args.end)
        else:
            rows = fred_fetch(args.indicator, args.start, args.end)
    except RuntimeError as exc:
        print(f"[BLOCKED] {exc}", file=sys.stderr)
        return 4
    except Exception as exc:
        print(f"[FAIL] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    if not rows:
        print("[FAIL] 未取到数据；检查指标代码、国家代码与年份范围。", file=sys.stderr)
        return 1
    rows.sort(key=lambda r: (r["country"], str(r["year"])))
    out = Path(args.out) if args.out else Path(f"{args.source}_{args.indicator}.csv".replace("/", "_"))
    write_rows(rows, out)
    if args.json:
        Path(args.json).write_text(json.dumps(rows, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    vals = [float(r["value"]) for r in rows if str(r["value"]).replace(".", "", 1).lstrip("-").isdigit()]
    print(f"[OK] {len(rows)} 条 -> {out}")
    if vals:
        print(f"     范围 {min(vals):g} .. {max(vals):g}；年份 "
              f"{min(str(r['year']) for r in rows)}–{max(str(r['year']) for r in rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
