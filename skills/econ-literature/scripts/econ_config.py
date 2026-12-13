#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Small local configuration reader shared by literature scripts.

Priority: explicit CLI argument > environment variable > user config file.
The config file lives outside the skill so it survives skill updates:

    ~/.dsh/econ-skills.json
    {"email": "you@example.com", "stata_exe": "D:/Stata18/StataMP-64.exe"}
"""
from __future__ import annotations

import json
import os
from pathlib import Path

_CACHE = None


def load() -> dict:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    _CACHE = {}
    for path in (Path.home() / ".dsh" / "econ-skills.json",
                 Path.home() / ".econ-skills.json"):
        try:
            if path.is_file():
                _CACHE = json.loads(path.read_text(encoding="utf-8-sig"))
                break
        except (OSError, json.JSONDecodeError):
            continue
    return _CACHE


def get(key: str, env_names=()):
    for name in env_names:
        val = os.environ.get(name)
        if val:
            return val.strip()
    val = load().get(key)
    return str(val).strip() if val else ""


def email() -> str:
    return get("email", ("UNPAYWALL_EMAIL", "CROSSREF_MAILTO", "ECON_EMAIL"))
