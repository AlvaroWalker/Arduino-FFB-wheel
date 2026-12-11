#!/usr/bin/env python3
"""Modern, reproducible firmware build (replaces the manual Arduino IDE 1.8.19 steps).

What this does, in one command (`python tools/build.py all`):

  1. Downloads a pinned arduino-cli into `.tools/` (project-local, nothing is
     installed system-wide, no files under %LOCALAPPDATA%/Arduino15 or ~/ are touched).
  2. Installs the pinned `arduino:avr@1.6.21` core into `.tools/arduino15`.
  3. Applies the vendored legacy FFB core from `arduino-1.8.5/hardware/.../cores/arduino`
     as an overlay on that local core copy, restoring the four 1.6.21 files
     (`IPAddress.cpp/.h`, `new.cpp/.h`, kept in `tools/core-compat/`) that the
     legacy core cannot provide. This replaces the old manual
     "rename the installed core folder and copy everything by hand" procedure.
  4. Compiles the `brWheel_my` sketch for Leonardo (and ProMicro with
     `--promicro`) for every firmware variant found in
     `brWheel_my/leonardo hex/fw_<version>/`, selecting options with
     `-D/-U` compiler flags instead of rewriting `Config.h` in place.

Why the legacy core/toolchain is pinned: the FFB HID/USB implementation in
`HID.cpp`/`USBCore.cpp` is tied to the old AVR core API and avr-gcc 4.9.2
(shipped with arduino:avr 1.6.21). It does not compile against the current
Arduino AVR core (1.8.x) or PlatformIO's framework-arduino-avr without a
port of the USB/HID layer, which is out of scope for a build modernization.

Usage:
  python tools/build.py setup                 # only download + install + overlay
  python tools/build.py build                 # Leonardo variants from .github/versions-to-build.txt
  python tools/build.py build --promicro      # also build ProMicro variants
  python tools/build.py build --only v250,v250x   # only these output names
  python tools/build.py all --promicro --zip build.zip
"""
from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKETCH_DIR = ROOT / "brWheel_my"
CONFIG_H = SKETCH_DIR / "Config.h"
LEO_BASE_DIR = SKETCH_DIR / "leonardo hex"
PRO_BASE_DIR = SKETCH_DIR / "promicro hex"
VENDORED_CORE = ROOT / "arduino-1.8.5" / "hardware" / "arduino" / "cores" / "arduino"
VENDORED_LIBS = ROOT / "arduino-1.8.5" / "libraries"
CORE_COMPAT = ROOT / "tools" / "core-compat"
VERSIONS_FILE = ROOT / ".github" / "versions-to-build.txt"

TOOLS_DIR = Path(os.environ.get("FFB_TOOLS_DIR", ROOT / ".tools"))
ARDUINO_CLI_VERSION = os.environ.get("ARDUINO_CLI_VERSION", "1.6.0")
AVR_CORE_VERSION = os.environ.get("AVR_CORE_VERSION", "1.6.21")

# Variant letter -> Config.h define (from README "Firmware versions (new)").
DEFINE_MAP = {
    "a": "USE_AUTOCALIB",
    "b": "USE_TWOFFBAXIS",
    "c": "USE_CENTERBTN",
    "e": "USE_EXTRABTN",
    "f": "USE_XY_SHIFTER",
    "g": "USE_MCP4725",
    "h": "USE_HATSWITCH",
    "i": "AVG_INPUTS",
    "k": "USE_SPLITAXIS",
    "l": "USE_LOAD_CELL",
    "s": "USE_ADS1015",
    "t": "USE_BTNMATRIX",
    "u": "USE_TCA9548",
    "w": "USE_AS5600",
    "x": "USE_ANALOGFFBAXIS",
    "z": "USE_ZINDEX",
}
COMPAT_FILES = ["IPAddress.cpp", "IPAddress.h", "new.cpp", "new.h"]


def cli_exe() -> Path:
    return TOOLS_DIR / ("arduino-cli.exe" if sys.platform.startswith("win") else "arduino-cli")


def cli_config() -> Path:
    cfg = TOOLS_DIR / "arduino-cli.yaml"
    data = (TOOLS_DIR / "arduino15").as_posix()
    downloads = (TOOLS_DIR / "downloads").as_posix()
    user = (TOOLS_DIR / "sketchbook").as_posix()
    cfg.write_text(
        "board_manager:\n  additional_urls: []\n"
        f"directories:\n  data: {data}\n  downloads: {downloads}\n  user: {user}\n",
        encoding="utf-8",
    )
    return cfg


def run_cli(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    cmd = [str(cli_exe()), "--config-file", str(cli_config()), *args]
    print("+", " ".join(cmd))
    return subprocess.run(cmd, check=check)


def download_arduino_cli() -> None:
    exe = cli_exe()
    if exe.exists():
        print(f"arduino-cli {ARDUINO_CLI_VERSION} already present: {exe}")
        return
    system = sys.platform
    machine = platform.machine().lower()
    if system.startswith("win"):
        archive = f"arduino-cli_{ARDUINO_CLI_VERSION}_Windows_64bit.zip"
    elif system == "darwin":
        arch = "ARM64" if machine in ("arm64", "aarch64") else "64bit"
        archive = f"arduino-cli_{ARDUINO_CLI_VERSION}_macOS_{arch}.tar.gz"
    else:  # linux
        arch = "ARM64" if machine in ("arm64", "aarch64") else "64bit"
        archive = f"arduino-cli_{ARDUINO_CLI_VERSION}_Linux_{arch}.tar.gz"
    url = f"https://downloads.arduino.cc/arduino-cli/{archive}"
    print(f"Downloading {url}")
    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    archive_path = TOOLS_DIR / archive
    urllib.request.urlretrieve(url, archive_path)
    if archive.endswith(".zip"):
        with zipfile.ZipFile(archive_path) as zf:
            zf.extractall(TOOLS_DIR)
    else:
        with tarfile.open(archive_path, "r:gz") as tf:
            tf.extractall(TOOLS_DIR)
    if not exe.exists():
        raise RuntimeError(f"arduino-cli binary not found after extracting {archive}")
    if not sys.platform.startswith("win"):
        exe.chmod(0o755)


def installed_core_dir() -> Path:
    return (
        TOOLS_DIR / "arduino15" / "packages" / "arduino" / "hardware" / "avr"
        / AVR_CORE_VERSION / "cores" / "arduino"
    )


def apply_core_overlay() -> None:
    """Replace the stock core in the *local* .tools copy with the vendored
    legacy FFB core, then restore the four 1.6.21 compat files."""
    stock_core = installed_core_dir()
    if not stock_core.exists():
        raise RuntimeError(f"Installed AVR core not found at {stock_core}; run setup first")
    if (stock_core / "HID.cpp").exists():
        print("Legacy FFB core overlay already applied (local .tools copy).")
    else:
        print(f"Applying vendored legacy core overlay -> {stock_core}")
        shutil.rmtree(stock_core)
        shutil.copytree(VENDORED_CORE, stock_core)
    for name in COMPAT_FILES:
        shutil.copy2(CORE_COMPAT / name, stock_core / name)


def setup() -> None:
    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    download_arduino_cli()
    core_pkg = TOOLS_DIR / "arduino15" / "packages" / "arduino" / "hardware" / "avr" / AVR_CORE_VERSION
    if not core_pkg.exists():
        run_cli("core", "update-index")
        run_cli("core", "install", f"arduino:avr@{AVR_CORE_VERSION}")
    else:
        print(f"arduino:avr@{AVR_CORE_VERSION} already installed in {TOOLS_DIR}")
    apply_core_overlay()
    run_cli("version", check=False)


def options_to_flags(options: str, promicro: bool) -> str:
    """Translate variant letters into -D/-U flags (no Config.h mutation)."""
    letters = set(options)
    defines: list[str] = []
    undefs: list[str] = []
    for ch in sorted(letters):
        if ch in DEFINE_MAP:
            defines.append(DEFINE_MAP[ch])
    if "n" in letters or "r" in letters:
        defines.append("USE_SHIFT_REGISTER")
    if "r" in letters:
        defines.append("USE_SN74ALS166N")
    # NOTE: -U does not work here because Config.h (re)defines these macros
    # by default; Config.h honours -DNO_EEPROM / -DNO_QUADRATURE_ENCODER instead.
    if "p" in letters:  # no EEPROM
        defines.append("NO_EEPROM")
    if "d" in letters or "w" in letters:  # no optical encoder / magnetic instead
        defines.append("NO_QUADRATURE_ENCODER")
    if promicro:
        defines.append("USE_PROMICRO")
    flags = [f"-D{d}" for d in defines] + [f"-U{u}" for u in undefs]
    return " ".join(flags)


def parse_variants(hex_dir: Path, version: str) -> list[tuple[str, str]]:
    variants: list[tuple[str, str]] = []
    if not hex_dir.exists():
        return variants
    for hex_path in sorted(hex_dir.glob("*.hex")):
        match = re.search(rf"{re.escape(version)}([a-z]*)", hex_path.name, flags=re.IGNORECASE)
        if match:
            variants.append((hex_path.name, match.group(1).lower()))
    return variants


def read_versions(cli_versions: str | None) -> list[str]:
    value = cli_versions or os.environ.get("VERSIONS")
    if not value and VERSIONS_FILE.exists():
        lines = [
            ln.strip()
            for ln in VERSIONS_FILE.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        value = " ".join(lines) if lines else None
    if not value:
        raise RuntimeError("No versions configured. Use --version or .github/versions-to-build.txt")
    return [p for p in re.split(r"[\s,]+", value.strip()) if p]


def compile_variant(fqbn: str, options: str, output_name: str, promicro: bool, output_dir: Path) -> None:
    stem = output_name.replace(".hex", "")
    build_dir = ROOT / "build" / fqbn.replace(":", "_") / stem
    build_dir.mkdir(parents=True, exist_ok=True)
    flags = options_to_flags(options, promicro)
    cmd = [
        "compile",
        "--fqbn", fqbn,
        "--libraries", str(VENDORED_LIBS),
        "--build-path", str(build_dir),
        str(SKETCH_DIR),
    ]
    if flags:
        cmd += [
            "--build-property", f"compiler.cpp.extra_flags={flags}",
            "--build-property", f"compiler.c.extra_flags={flags}",
        ]
    print(f"Building {output_name} (options={options or '-'}, promicro={promicro}) flags: {flags or '(defaults)'}")
    run_cli(*cmd)
    hex_candidates = sorted(build_dir.glob("*.hex"))
    if not hex_candidates:
        raise RuntimeError(f"No HEX produced for {output_name}")
    preferred = [p for p in hex_candidates if "with_bootloader" not in p.name]
    hex_path = preferred[0] if preferred else hex_candidates[0]
    output_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(hex_path, output_dir / output_name)


def build(args: argparse.Namespace) -> int:
    versions = read_versions(args.version)
    only = {s.strip() for s in args.only.split(",") if s.strip()} if args.only else None

    def wanted(output_name: str) -> bool:
        if not only:
            return True
        stem = output_name.replace(".hex", "")
        return (
            output_name in only
            or stem in only
            or stem.rsplit("_", 1)[-1] in only
        )

    failures: list[str] = []
    built: list[str] = []
    hex_dirs: list[Path] = []

    for version in versions:
        leo_dir = LEO_BASE_DIR / f"fw_{version}"
        pro_dir = PRO_BASE_DIR / f"fw_{version}"
        for output_name, options in parse_variants(leo_dir, version):
            if not wanted(output_name):
                continue
            if leo_dir not in hex_dirs:
                hex_dirs.append(leo_dir)
            try:
                compile_variant("arduino:avr:leonardo", options, output_name, False, leo_dir)
                built.append(output_name)
            except subprocess.CalledProcessError:
                failures.append(output_name)
                print(f"FAILED: {output_name}", file=sys.stderr)
        if args.promicro:
            for output_name, options in parse_variants(pro_dir, version):
                if not wanted(output_name):
                    continue
                opts = options[:-1] if options.endswith("m") else options
                if pro_dir not in hex_dirs:
                    hex_dirs.append(pro_dir)
                try:
                    compile_variant("arduino:avr:micro", opts, output_name, True, pro_dir)
                    built.append(output_name)
                except subprocess.CalledProcessError:
                    failures.append(output_name)
                    print(f"FAILED: {output_name}", file=sys.stderr)

    if args.zip:
        zip_path = Path(args.zip)
        if zip_path.exists():
            zip_path.unlink()
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for hex_dir in hex_dirs:
                for hex_path in sorted(hex_dir.glob("*.hex")):
                    zf.write(hex_path, hex_path.relative_to(ROOT))
        print(f"Wrote {zip_path} ({len(built)} variant(s) built this run)")

    print(f"Built {len(built)} variant(s).")
    if failures:
        print("Build failed for: " + ", ".join(sorted(failures)), file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("setup", help="Download pinned arduino-cli + AVR core and apply the legacy core overlay")
    p_build = sub.add_parser("build", help="Compile firmware variants (setup must have run)")
    p_all = sub.add_parser("all", help="setup + build")
    for p in (p_build, p_all):
        p.add_argument("--version", help="Firmware version(s), e.g. v250 (default: .github/versions-to-build.txt)")
        p.add_argument("--only", help="Comma-separated output names or version tags to build, e.g. v250x")
        p.add_argument("--promicro", action="store_true", help="Also build ProMicro variants")
        p.add_argument("--zip", help="Write a zip with the hex folders, e.g. build.zip")
    args = parser.parse_args(argv)
    if args.command == "setup":
        setup()
        return 0
    if args.command == "all":
        setup()
    return build(args)


if __name__ == "__main__":
    raise SystemExit(main())
