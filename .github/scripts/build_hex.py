#!/usr/bin/env python3
"""Backward-compatible shim: the build logic now lives in tools/build.py.

Kept so any existing CI/command referencing this path keeps working.
`VERSIONS` and `ZIP_PATH` environment variables are still honoured.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import build as build_module  # noqa: E402

if __name__ == "__main__":
    argv = ["all", "--promicro"]
    zip_path = build_module.os.environ.get("ZIP_PATH")
    if zip_path:
        argv += ["--zip", zip_path]
    raise SystemExit(build_module.main(argv))
