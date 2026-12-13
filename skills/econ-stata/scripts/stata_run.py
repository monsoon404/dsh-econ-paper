#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run a Stata do-file in batch mode, wait for completion, and report errors.

Why this script exists
----------------------
Stata's batch mode is deceptively fragile:
  * the do-file path must be absolute, otherwise the .log lands elsewhere;
  * on Windows + MSYS2 the ``/e`` switch is rewritten as a path unless
    ``MSYS2_ARG_CONV_EXCL=/e`` is set;
  * a failed do-file never prints ``end of do-file``, so a naive waiter hangs;
  * Stata may exit 0 even when the do-file raised ``r(...)``.

This runner fixes all four, is cross-platform, and returns machine-readable
results (JSON) so an agent can decide what to do next.

Usage
-----
    python stata_run.py job.do
    python stata_run.py job.do --timeout 1800 --json-out run.json
    python stata_run.py job.do --stata "D:/Stata18/StataMP-64.exe"
    python stata_run.py --list-candidates

Exit codes: 0 ok, 2 usage, 3 Stata not found, 4 do-file missing,
5 timeout, 6 do-file error r(), 7 no log produced, 8 Stata crashed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

IS_WIN = os.name == "nt"
ERROR_RE = re.compile(r"^\s*r\((\d+)\);\s*$", re.M)
DONE_MARKER = "end of do-file"
# Additional Stata failure shapes that do not always end in r();
SOFT_ERRORS = (
    "unable to obtain a license",
    "license has expired",
    "cannot open",
    "not found",
    "unrecognized command",
)


def _glob_dirs(root: Path, pattern: str):
    try:
        return sorted((p for p in root.glob(pattern) if p.is_dir()), reverse=True)
    except OSError:
        return []


def find_stata(explicit: str | None = None) -> list[Path]:
    """Return candidate Stata executables in preference order."""
    candidates: list[Path] = []

    def add(p):
        p = Path(p)
        if p.is_file() and p not in candidates:
            candidates.append(p)

    if explicit:
        add(explicit)
        return candidates
    env = os.environ.get("STATA_EXE") or os.environ.get("STATA_PATH")
    if env:
        add(env)
        return candidates
    # User-level config written by the econ skills (survives skill updates).
    try:
        import json
        for cfg_path in (Path.home() / ".dsh" / "econ-skills.json",
                         Path.home() / ".econ-skills.json"):
            if cfg_path.is_file():
                configured = json.loads(cfg_path.read_text(encoding="utf-8-sig")).get("stata_exe")
                if configured:
                    add(configured)
                    if candidates:
                        return candidates
    except Exception:
        pass

    names = ["StataMP-64.exe", "StataSE-64.exe", "StataBE-64.exe",
             "StataMP.exe", "StataSE.exe", "Stata.exe"]
    if IS_WIN:
        for key in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
            base = os.environ.get(key)
            if not base:
                continue
            for d in _glob_dirs(Path(base), "Stata*"):
                for n in names:
                    add(d / n)
        # Drive-root installs such as D:\Stata18 (very common in China)
        for drive in "CDEFGH":
            root = Path(f"{drive}:/")
            if not root.exists():
                continue
            for d in _glob_dirs(root, "Stata*"):
                for n in names:
                    add(d / n)
        # PATH
        for n in names:
            p = shutil.which(n)
            if p:
                add(p)
    else:
        mac = Path("/Applications/Stata")
        if mac.is_dir():
            for app in sorted(mac.glob("*.app")):
                for n in ("StataMP", "StataSE", "StataBE", "Stata"):
                    add(app / "Contents" / "MacOS" / n)
        for n in ("stata-mp", "stata-se", "stata-be", "stata"):
            p = shutil.which(n)
            if p:
                add(p)
    return candidates


def read_text(path: Path) -> str:
    """Stata 18 writes UTF-8; older/Chinese locales may write GB18030."""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return path.read_text(encoding=enc).replace("\ufeff", "")
        except UnicodeDecodeError:
            continue
        except OSError:
            return ""
    return ""


def _kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        if IS_WIN:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=20)
        else:
            os.killpg(os.getpgid(proc.pid), 15)
            time.sleep(1)
            if proc.poll() is None:
                os.killpg(os.getpgid(proc.pid), 9)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _error_context(log_text: str, radius: int = 10):
    """Return the last r(...) error plus surrounding log lines."""
    matches = list(ERROR_RE.finditer(log_text))
    if not matches:
        return None
    m = matches[-1]
    before = log_text[: m.start()].splitlines()[-radius:]
    return {
        "code": int(m.group(1)),
        "line": log_text[: m.start()].count("\n") + 1,
        "context": before + [m.group(0).strip()],
    }


def run(do_file: str, timeout: int = 1800, stata_exe: str | None = None,
        keep_prev_log: bool = True, poll: float = 0.5) -> dict:
    do_path = Path(do_file).expanduser()
    if not do_path.is_absolute():
        do_path = (Path.cwd() / do_path).resolve()
    else:
        do_path = do_path.resolve()
    if not do_path.is_file():
        return {"ok": False, "reason": "do_file_missing", "do": str(do_path),
                "message": f"do 文件不存在: {do_path}"}

    cands = find_stata(stata_exe)
    if not cands:
        return {"ok": False, "reason": "stata_not_found", "do": str(do_path),
                "message": "未找到 Stata 可执行文件；请用 --stata 指定，或设置 STATA_EXE。"}
    stata = cands[0]

    # Stata rejects a UTF-8 BOM at the start of a do-file ("clear is not a
    # valid command name").  PowerShell's Set-Content -Encoding UTF8 adds one,
    # so strip it in place before running.
    try:
        raw = do_path.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            do_path.write_bytes(raw[3:])
    except OSError:
        pass

    log_path = do_path.with_suffix(".log")
    if log_path.exists():
        prev = log_path.with_suffix(".log.prev")
        try:
            if keep_prev_log:
                if prev.exists():
                    prev.unlink()
                log_path.replace(prev)
            else:
                log_path.unlink()
        except OSError:
            pass

    if IS_WIN:
        cmd = [str(stata), "/e", "do", str(do_path)]
        env = os.environ.copy()
        # Required when launched through MSYS2/Git-Bash; harmless in cmd.exe.
        env["MSYS2_ARG_CONV_EXCL"] = "/e"
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        kwargs = {"creationflags": creationflags}
    else:
        cmd = [str(stata), "-b", "do", str(do_path)]
        env = os.environ.copy()
        kwargs = {"start_new_session": True}

    started = time.time()
    try:
        proc = subprocess.Popen(cmd, cwd=str(do_path.parent), env=env,
                                stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE, **kwargs)
    except OSError as exc:
        return {"ok": False, "reason": "launch_failed", "do": str(do_path),
                "stata": str(stata), "message": f"启动 Stata 失败: {exc}"}

    timed_out = False
    done = False
    errored = None
    no_log_deadline = started + 90
    try:
        while True:
            elapsed = time.time() - started
            if elapsed > timeout:
                timed_out = True
                break
            if log_path.exists():
                text = read_text(log_path)
                if DONE_MARKER in text:
                    done = True
                    # Give Stata a moment to flush and exit.
                    try:
                        proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        pass
                    break
                m = ERROR_RE.search(text)
                if m:
                    errored = _error_context(text)
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        pass
                    break
            if proc.poll() is not None:
                # Process ended: final read, then decide.
                text = read_text(log_path) if log_path.exists() else ""
                done = DONE_MARKER in text
                if ERROR_RE.search(text):
                    errored = _error_context(text)
                break
            if elapsed > 60 and not log_path.exists() and time.time() > no_log_deadline:
                break
            time.sleep(poll)
    finally:
        _kill_tree(proc)

    elapsed = round(time.time() - started, 1)
    text = read_text(log_path) if log_path.exists() else ""
    rc = proc.returncode
    result = {
        "ok": bool(done and not errored),
        "do": str(do_path),
        "log": str(log_path) if log_path.exists() else None,
        "stata": str(stata),
        "elapsed_sec": elapsed,
        "exit_code": rc,
        "completed": done,
        "timed_out": timed_out,
        "error": errored,
        "log_bytes": len(text.encode("utf-8", "replace")),
    }

    if errored:
        result["reason"] = "stata_error"
        result["message"] = f"Stata 报错 r({errored['code']})，见日志 {log_path}"
    elif timed_out:
        result["reason"] = "timeout"
        result["message"] = f"超时 {timeout}s，已终止 Stata；日志 {log_path}"
    elif done:
        result["reason"] = "ok"
        result["message"] = f"运行完成（{elapsed}s）"
    elif not log_path.exists():
        result["reason"] = "no_log"
        result["message"] = (
            "未生成日志。依次核对：① do 文件是否绝对路径；"
            "② Stata 是否被其他实例占用授权；③ 是否有残留 Stata 进程。")
    else:
        result["reason"] = "incomplete"
        result["message"] = "日志存在但既无 'end of do-file' 也无 r() 报错，可能被强制中断。"

    # Bounded tail for the human/agent, never the whole log.
    lines = text.splitlines()
    result["tail"] = lines[-40:]
    result["errors_all"] = [
        {"code": int(m.group(1)), "line": text[: m.start()].count("\n") + 1}
        for m in ERROR_RE.finditer(text)
    ]
    if not result["error"] and result["errors_all"]:
        result["error"] = _error_context(text)
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="批处理运行 Stata do 文件，等待完成并解析报错（跨平台）")
    ap.add_argument("do_file", nargs="?", help="要运行的 .do 文件")
    ap.add_argument("--timeout", type=int, default=1800, help="超时秒数，默认 1800")
    ap.add_argument("--stata", help="Stata 可执行文件路径")
    ap.add_argument("--json-out", help="把结果写入 JSON 文件")
    ap.add_argument("--quiet", action="store_true", help="只输出 JSON")
    ap.add_argument("--list-candidates", action="store_true", help="列出探测到的 Stata")
    args = ap.parse_args(argv)

    if args.list_candidates:
        cands = find_stata(args.stata)
        if not cands:
            print("未找到 Stata。", file=sys.stderr)
            return 3
        for p in cands:
            print(p)
        return 0
    if not args.do_file:
        ap.print_help()
        return 2

    res = run(args.do_file, timeout=args.timeout, stata_exe=args.stata)
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.quiet or args.json_out:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        tag = "OK" if res["ok"] else "FAIL"
        print(f"[{tag}] {res.get('message')}")
        print(f"  do : {res['do']}")
        print(f"  log: {res.get('log')}")
        print(f"  stata: {res.get('stata')}  用时: {res.get('elapsed_sec')}s")
        if res.get("error"):
            print(f"  报错 r({res['error']['code']})，上文：")
            for line in res["error"]["context"]:
                print("    " + line)
        if res["reason"] != "ok" and res.get("tail"):
            print("  --- 日志末尾 ---")
            for line in res["tail"][-20:]:
                print("    " + line)
    return 0 if res["ok"] else {
        "stata_not_found": 3, "do_file_missing": 4, "timeout": 5,
        "stata_error": 6, "no_log": 7, "launch_failed": 8,
    }.get(res.get("reason"), 1)


if __name__ == "__main__":
    sys.exit(main())
