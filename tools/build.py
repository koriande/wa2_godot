#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build release artifacts from the project's Godot export presets.

Usage:
    python3 tools/build.py --list
    python3 tools/build.py macOS_cn macOS_jp
    python3 tools/build.py android_cn android_jp
    python3 tools/build.py windows_cn

The output paths come from export_presets.cfg and follow the convention
``build/wa2_godot_<lang>_<platform>_<arch>.<dmg|apk|zip>``.

macOS presets are exported as a real ``WHITE ALBUM2.app`` bundle, their
Info.plist name is updated, they are re-signed ad-hoc, and a DMG is created
at the preset's export path.  Other platforms are exported directly by Godot.
"""
import argparse
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

APP_NAME = "WHITE ALBUM2"
APP_BUNDLE_NAME = APP_NAME + ".app"
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def parse_value(raw):
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        return raw[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return raw


def load_presets(path):
    presets = {}
    current = None
    section = None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1]
            match = re.fullmatch(r"preset\.(\d+)", name)
            if match:
                current = {"name": "", "platform": "", "options": {}}
                presets[int(match.group(1))] = current
                section = "preset"
            elif current is not None and re.fullmatch(r"preset\.\d+\.options", name):
                section = "options"
            else:
                current = None
                section = None
            continue
        if current is None or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if section == "options":
            current["options"][key] = parse_value(value)
        else:
            current[key] = parse_value(value)
    return list(presets.values())


def resolve_godot(explicit):
    candidates = []
    if explicit:
        candidates.append(explicit)
    for variable in ("GODOT", "GODOT_BIN", "GODOT4"):
        value = os.environ.get(variable)
        if value:
            candidates.append(value)
    if sys.platform == "darwin":
        candidates.extend(
            [
                "/Applications/Godot_mono.app/Contents/MacOS/Godot",
                "/Applications/Godot.app/Contents/MacOS/Godot",
            ]
        )
    for name in ("godot", "godot4", "Godot"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise SystemExit(
        "error: Godot executable not found; set GODOT or pass --godot /path/to/Godot"
    )


def run(command):
    print("+ " + shlex.join(str(part) for part in command))
    subprocess.run([str(part) for part in command], check=True)


def check_local_assets(project):
    required = [
        project / "assets" / "icon" / "wa2_icon.png",
        project / "assets" / "fonts" / "cn" / "本体80.png",
        project / "assets" / "grp" / "T0100.png",
    ]
    missing = [str(path.relative_to(project)) for path in required if not path.is_file()]
    if missing:
        raise SystemExit(
            "error: local game assets are missing (%s);\n"
            "run `python3 tools/extract_assets.py --game-root /path/to/game` first"
            % ", ".join(missing)
        )


def patch_macos_plist(app_path):
    plist_path = app_path / "Contents" / "Info.plist"
    with plist_path.open("rb") as handle:
        info = plistlib.load(handle)
    info["CFBundleName"] = APP_NAME
    info["CFBundleDisplayName"] = APP_NAME
    with plist_path.open("wb") as handle:
        plistlib.dump(info, handle, fmt=plistlib.FMT_XML, sort_keys=False)


def resign_macos_app(app_path):
    proc = subprocess.run(
        ["codesign", "-d", "--entitlements", ":-", str(app_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    entitlements = proc.stdout.strip() if proc.returncode == 0 else ""
    if "<plist" in entitlements:
        fd, entitlements_path = tempfile.mkstemp(prefix="wa2_entitlements_", suffix=".plist")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(entitlements)
            run(
                [
                    "codesign",
                    "--force",
                    "--deep",
                    "--sign",
                    "-",
                    "--entitlements",
                    entitlements_path,
                    str(app_path),
                ]
            )
        finally:
            try:
                os.unlink(entitlements_path)
            except OSError:
                pass
    else:
        run(["codesign", "--force", "--deep", "--sign", "-", str(app_path)])


def export_macos(godot, project, preset, output):
    with tempfile.TemporaryDirectory(prefix="wa2_build_") as temp_dir:
        staging = Path(temp_dir) / "dmg"
        staging.mkdir()
        app_path = staging / APP_BUNDLE_NAME
        run(
            [
                godot,
                "--headless",
                "--path",
                str(project),
                "--export-release",
                preset["name"],
                str(app_path),
            ]
        )
        if not app_path.is_dir():
            raise SystemExit("error: Godot did not create %s" % app_path)
        patch_macos_plist(app_path)
        resign_macos_app(app_path)
        (staging / "Applications").symlink_to("/Applications")
        output.parent.mkdir(parents=True, exist_ok=True)
        run(
            [
                "hdiutil",
                "create",
                "-volname",
                APP_NAME,
                "-srcfolder",
                str(staging),
                "-ov",
                "-format",
                "UDZO",
                str(output),
            ]
        )


def export_preset(godot, project, preset):
    output_text = preset.get("export_path", "").strip()
    if not output_text:
        raise SystemExit("error: preset %s has no export_path" % preset["name"])
    output = Path(output_text)
    if not output.is_absolute():
        output = project / output
    if preset.get("platform") == "macOS":
        if output.suffix.lower() != ".dmg":
            raise SystemExit("error: macOS preset %s must export to a .dmg" % preset["name"])
        export_macos(godot, project, preset, output)
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        run(
            [
                godot,
                "--headless",
                "--path",
                str(project),
                "--export-release",
                preset["name"],
                str(output),
            ]
        )
    if not output.exists():
        raise SystemExit("error: export did not create %s" % output)
    print("Built %s" % output)


def main():
    parser = argparse.ArgumentParser(
        description="Build release artifacts from Godot export presets."
    )
    parser.add_argument("presets", nargs="*", metavar="PRESET", help="Preset name(s) to build")
    parser.add_argument("--all", action="store_true", help="Build every preset")
    parser.add_argument("--list", action="store_true", help="List available presets")
    parser.add_argument("--godot", help="Path to the Godot editor executable")
    args = parser.parse_args()

    project = PROJECT_ROOT
    presets = load_presets(project / "export_presets.cfg")
    by_name = {preset["name"]: preset for preset in presets}

    if args.list:
        for preset in presets:
            output = Path(preset.get("export_path", ""))
            print("%-16s %-16s %s" % (preset["name"], preset.get("platform", ""), output))
        return 0

    names = [preset["name"] for preset in presets] if args.all else args.presets
    if not names:
        parser.error("choose at least one preset (or use --all / --list)")
    unknown = [name for name in names if name not in by_name]
    if unknown:
        raise SystemExit(
            "error: unknown preset(s): %s; available: %s"
            % (", ".join(unknown), ", ".join(by_name))
        )

    godot = resolve_godot(args.godot)
    check_local_assets(project)
    for name in names:
        export_preset(godot, project, by_name[name])
    return 0


if __name__ == "__main__":
    sys.exit(main())
