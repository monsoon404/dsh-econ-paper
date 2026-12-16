#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CSMAR 单表查询接口采集工具（无订阅 / 页面不稳定时的替代路径）。

背景与完整说明见 ../references/csmar-api-access.md

环境变量（逐次获取，勿写入代码）：
  CSMAR_BASE       站点根 URL，如 http://datat.hd11.kstgg.com
  CSMAR_TOKEN      请求头 Token（浏览器里任一 /api/csmar-main 请求头，或页面 localStorage.Token）
  CSMAR_SIGNCODE   请求头 signCode（同请求头，或 cookie signCode）
  CSMAR_COOKIE     Cookie 字符串（至少含登录会话 cookie，如 ddhgguuy_session=...）
  CSMAR_FILEHOST   文件下载域名（镜像 config.js 的 filehost，如 http://file.hd11.kstgg.com/）
  CSMAR_WORKERS    （可选）并行分块数，默认 12

用法：
  python csmar_fetch.py --dbs 3
  python csmar_fetch.py --tree 37
  python csmar_fetch.py --fields 224
  python csmar_fetch.py --download 224 --field-list "证券代码,统计截止日期,报表类型,资产总计" \
      --start 2009-01-01 --end 2024-12-31 --cond "Typrep=A" --out raw --tag 资产负债表

只依赖标准库。
"""
import argparse
import concurrent.futures as cf
import json
import os
import sys
import time
import urllib.parse
import urllib.request
import zipfile

BASE = os.environ.get("CSMAR_BASE", "").rstrip("/")
TOKEN = os.environ.get("CSMAR_TOKEN", "")
SIGNCODE = os.environ.get("CSMAR_SIGNCODE", "")
COOKIE = os.environ.get("CSMAR_COOKIE", "")
FILEHOST = os.environ.get("CSMAR_FILEHOST", "").rstrip("/") + "/"
WORKERS = int(os.environ.get("CSMAR_WORKERS", "12"))
CHUNK = 2 * 1024 * 1024

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"


def _hdr(extra=None):
    h = {
        "User-Agent": UA,
        "Cookie": COOKIE,
        "Accept": "application/json",
        "Token": TOKEN,
        "Lang": "zh",
        "belong": "0",
        "signCode": SIGNCODE,
    }
    if extra:
        h.update(extra)
    return h


def _check_env():
    missing = [k for k, v in (("CSMAR_BASE", BASE), ("CSMAR_TOKEN", TOKEN),
                              ("CSMAR_SIGNCODE", SIGNCODE), ("CSMAR_COOKIE", COOKIE)) if not v]
    if missing:
        sys.exit("缺少环境变量: %s（见 references/csmar-api-access.md）" % ", ".join(missing))


def _get(path):
    req = urllib.request.Request(BASE + path, headers=_hdr())
    with urllib.request.urlopen(req, timeout=90) as r:
        j = json.loads(r.read().decode("utf-8", "ignore"))
    if j.get("code") not in (0, None):
        raise RuntimeError("API 错误(%s): %s" % (j.get("code"), j.get("msg")))
    return j.get("data")


def _post(path, payload):
    h = _hdr({"Content-Type": "application/json;charse=UTF-8"})
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:
        j = json.loads(r.read().decode("utf-8", "ignore"))
    if j.get("code") not in (0, None):
        raise RuntimeError("API 错误(%s): %s" % (j.get("code"), j.get("msg")))
    return j.get("data")


# ---------- metadata ----------

def list_series():
    d = _get("/api/csmar-main/single/getSeriesTree/-1") or {}
    return d.get("seriesTrees", []), d.get("typeDatabaseVo", {}).get("databaseList", [])


def list_databases(series_id):
    d = _get("/api/csmar-main/single/getDatabaseList/%s/-1" % series_id) or {}
    return d.get("databaseList", [])


def flatten_tables(nodes, out=None):
    out = [] if out is None else out
    for n in nodes or []:
        if str(n.get("id", "")).startswith("table-"):
            out.append((n["id"].replace("table-", ""), n.get("name")))
        flatten_tables(n.get("children") or [], out)
    return out


def list_tables(db_id):
    d = _get("/api/csmar-main/single/getSingleTableLeftTree/%s" % db_id) or {}
    return flatten_tables(d.get("tableTrees", []))


def table_init(table_id):
    return _get("/api/csmar-main/single/getSingleTableInit/%s" % table_id)


def table_fields(table_id):
    d = _get("/api/csmar-main/single/getSampleData/%s" % table_id) or {}
    return d.get("fieldInfoVos", [])


# ---------- query / download ----------

def _cond_dtos(conds):
    """conds: ["Typrep=A", "Accper LIKE %12-31"] → conditionDtos。
    character: 0> 1>= 2< 3<= 4= 5!= 6LIKE 7NOT LIKE 8IS NULL 9IS NOT NULL"""
    out = []
    for i, c in enumerate(conds or []):
        c = c.strip()
        for op, ch in ((" NOT LIKE ", "7"), (" LIKE ", "6"), ("!=", "5"), (">=", "1"),
                       ("<=", "3"), ("=", "4"), (">", "0"), ("<", "2")):
            if op in c:
                field, val = c.split(op, 1)
                out.append({"field": field.strip(), "character": ch, "condition": val.strip(),
                            "conditionRelation": "0" if i == 0 else "1", "name": c})
                break
        else:
            raise SystemExit("无法解析条件: %r（示例: Typrep=A 或 Accper LIKE %%12-31）" % c)
    return out


def _download_blob(url, out_path, workers=WORKERS):
    """filehost 单连接限速，用 Range 分块并行下。"""
    h = {"User-Agent": UA, "Cookie": COOKIE}
    req = urllib.request.Request(url, method="HEAD", headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            total = int(r.headers.get("Content-Length") or 0)
    except Exception:
        total = 0
    if not total:
        rq = urllib.request.Request(url, headers=h)
        with urllib.request.urlopen(rq, timeout=600) as r:
            open(out_path, "wb").write(r.read())
        return out_path

    def fetch(a, b):
        rq = urllib.request.Request(url, headers=dict(h, **{"Range": "bytes=%d-%d" % (a, b)}))
        last = None
        for attempt in range(4):
            try:
                with urllib.request.urlopen(rq, timeout=180) as r:
                    return r.read()
            except Exception as e:
                last = e
                time.sleep(2)
        raise last

    ranges = [(s, min(s + CHUNK - 1, total - 1)) for s in range(0, total, CHUNK)]
    t0 = time.time()
    parts = [None] * len(ranges)
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(fetch, a, b): i for i, (a, b) in enumerate(ranges)}
        for f in cf.as_completed(futs):
            parts[futs[f]] = f.result()
            print("  %d/%d chunks" % (sum(1 for p in parts if p is not None), len(parts)), flush=True)
    with open(out_path, "wb") as fo:
        for p in parts:
            fo.write(p)
    print("downloaded %.1f MB in %.0fs (%.0f KB/s)" %
          (total / 1048576, time.time() - t0, total / 1024 / max(time.time() - t0, 1)), flush=True)
    return out_path


def download(table_id, field_titles, start, end, conds=None, out_dir=".", tag="", timeout=1800):
    init = table_init(table_id)
    fields = table_fields(table_id)
    by_title = {f.get("fieldTitle"): f for f in fields}
    # 自动补齐代码字段与时间字段（未显式给出时）
    auto = [init.get("codeFieldVo", {}).get("fieldTitle"), init.get("timeFieldVo", {}).get("fieldTitle")]
    titles = list(field_titles)
    for a in auto:
        if a and a not in titles:
            titles.append(a)
    miss = [t for t in titles if t not in by_title]
    if miss:
        raise SystemExit("字段不存在: %s\n可用字段: %s" % (miss, " | ".join(list(by_title)[:60])))

    payload = {
        "codeId": "", "codeStr": "",
        "fieldStr": ",".join(str(by_title[t]["id"]) for t in titles),
        "fileOutType": "2",
        "tableName": init["tableName"], "tableNamePhy": init["tableNamePhy"],
        "planName": "", "mail": "",
        "codeSetField": init["codeFieldVo"]["field"],
        "timeSetField": init["timeFieldVo"]["field"],
        "conditionDtos": _cond_dtos(conds),
        "startTime": start, "endTime": end,
        "estimateTime": init.get("estimateTime", 1),
        "tableId": init["id"], "downloadType": "0",
        "frequency": init.get("frequency", 0),
    }
    oid = _post("/api/csmar-main/single/saveOutline", payload)
    _post("/api/csmar-main/singleData/pack",
          {"codeSetField": init["codeFieldVo"]["field"], "mail": "",
           "outlineId": oid, "timeSetField": init["timeFieldVo"]["field"], "planName": ""})

    rec, t0 = None, time.time()
    while time.time() - t0 < timeout:
        lst = _get("/api/csmar-main/userCenter/getRecordList") or []
        for x in lst:
            if str(x.get("outlineId")) == str(oid):
                rec = x
                break
        status = str(rec.get("status")) if rec else None
        if rec and status == "1" and rec.get("isValid") == "1":
            break
        if status == "0":
            raise RuntimeError("打包失败 status=0（record %s）" % rec.get("id"))
        print("  waiting pack… status=%s" % status, flush=True)
        time.sleep(5)
    if not rec or str(rec.get("status")) != "1":
        raise RuntimeError("打包超时，outlineId=%s" % oid)

    rd = _get("/api/csmar-main/userCenter/recordDownload/%s" % rec["id"]) or {}
    fpath, spec = rd.get("filePath"), rd.get("specFileName")
    print("record %s -> %s (%s)" % (rec["id"], spec, rd.get("fileSize")), flush=True)

    url = FILEHOST + fpath + "?attname=" + urllib.parse.quote(spec or tag) + ".zip"
    os.makedirs(out_dir, exist_ok=True)
    zpath = os.path.join(out_dir, (tag or init["tableNamePhy"]) + ".zip")
    _download_blob(url, zpath)

    # 解包：DES txt + xlsx
    with zipfile.ZipFile(zpath) as z:
        for i in z.infolist():
            if i.filename.endswith(".xlsx"):
                outp = os.path.join(out_dir, i.filename)
                open(outp, "wb").write(z.read(i.filename))
                print("extracted:", outp, i.file_size, flush=True)
                return outp
    print("zip 中未见 xlsx：", zpath)
    return zpath


def read_csmar_xlsx(path):
    """CSMAR 导出 xlsx 的前三行是 英文字段 / 中文标签 / 单位，读法：
    pd.read_excel(path, header=None) → row0 为列名，丢掉 row1、row2。"""
    import pandas as pd
    df = pd.read_excel(path, header=None)
    df.columns = [str(c) for c in df.iloc[0].tolist()]
    return df.iloc[3:].reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser(description="CSMAR 单表查询接口采集")
    ap.add_argument("--dbs", help="列出某 series 的数据库及 useable 状态，如 3")
    ap.add_argument("--tree", help="列出某数据库的表（databaseId，如财务报表 37）")
    ap.add_argument("--fields", help="列出某表字段（tableId，如资产负债表 224）")
    ap.add_argument("--download", help="下载某表（tableId）")
    ap.add_argument("--name", help="用表名代替 tableId（需先 --tree 查到 id；直接传 id 更稳）")
    ap.add_argument("--fields-list", "--field-list", dest="field_list",
                    help="逗号分隔的中文字段名（--download 时用）")
    ap.add_argument("--start", default="2009-01-01")
    ap.add_argument("--end", default="2024-12-31")
    ap.add_argument("--cond", action="append", default=[],
                    help="条件，可多次，如 --cond Typrep=A --cond \"Accper LIKE %%-12-31\"")
    ap.add_argument("--out", default=".")
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    _check_env()

    if a.dbs:
        lst = list_databases(a.dbs)
        print("共 %d 个数据库，usable=%d" % (len(lst), sum(1 for x in lst if x.get("useable"))))
        for x in lst:
            print("%-6s %-30s useable=%s" % (x.get("id"), x.get("databaseName"), x.get("useable")))
    if a.tree:
        for tid, nm in list_tables(a.tree):
            print("%-8s %s" % (tid, nm))
    if a.fields:
        for f in table_fields(a.fields):
            print("%-10s %s" % (f.get("id"), f.get("fieldTitle")))
    if a.download:
        if not a.field_list:
            sys.exit("--download 需要 --fields-list \"证券代码,统计截止日期,...\"")
        fs = [x.strip() for x in a.field_list.split(",") if x.strip()]
        download(a.download, fs, a.start, a.end, conds=a.cond, out_dir=a.out, tag=a.tag)


if __name__ == "__main__":
    main()
