#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Extract the local UI assets needed by wa2_godot from the original WA2 PC game.

The game's own data (PAKs and the movie files) is read at runtime from a
user-selected PC game folder.  This tool creates the Godot-side assets that
must live inside the project because scenes reference them directly:

  assets/grp/*.png        shared images and Chinese-patch overrides
  assets/grp/*.ani        referenced animation descriptors
  assets/grp_jp/*.png     Japanese versions of the patch-overridden images
  assets/fonts/cn/*.png   Chinese bitmap fonts (fon.pak)
  assets/fonts/jp/*.png   Japanese bitmap fonts (fnt.pak)
  assets/se/*.WAV         system sound effects (SE.PAK)

The output directories are intentionally git-ignored: extracted game data must
not be committed.  Nothing is written into the game installation directory.

Requires the PC game folder with the Chinese patch applied (the patch adds the
`grp/` override directory, `fon.pak`, and `ck-gal.pak`).
"""
import argparse
import os
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pak import read_entries, extract

try:
    from PIL import Image
except ImportError:
    # Pillow is optional.  A small pure-Python PNG encoder is used if missing.
    Image = None


def decode_tga(data):
    """Decode uncompressed type-1 (paletted) and type-2 (truecolor) TGA to RGBA bytes."""
    if len(data) < 18:
        raise ValueError("TGA too short")
    id_len, _cmap_type, img_type = data[0], data[1], data[2]
    cmap_first, cmap_len, cmap_bits = struct.unpack("<HHB", data[3:8])
    width, height, depth, desc = struct.unpack("<HHBB", data[12:18])
    if img_type not in (1, 2):
        raise ValueError("unsupported TGA image type %d" % img_type)
    off = 18 + id_len
    if img_type == 1:
        if depth != 8 or cmap_bits not in (24, 32):
            raise ValueError("unsupported paletted TGA depth %d/%d" % (depth, cmap_bits))
        step = cmap_bits // 8
        pal_bytes = data[off:off + cmap_len * step]
        off += cmap_len * step
        if cmap_bits == 32:
            palette = [
                (b, g, r, a)
                for b, g, r, a in (pal_bytes[i:i + 4] for i in range(0, len(pal_bytes), 4))
            ]
        else:
            palette = [
                (b, g, r, 255)
                for b, g, r in (pal_bytes[i:i + 3] for i in range(0, len(pal_bytes), 3))
            ]
        pixel_bytes = width * height
        indices = data[off:off + pixel_bytes]
        if len(indices) != pixel_bytes:
            raise ValueError("truncated TGA index data")
        out = bytearray(width * height * 4)
        for i, idx in enumerate(indices):
            p = palette[idx - cmap_first] if idx >= cmap_first else (0, 0, 0, 0)
            out[i * 4:i * 4 + 4] = bytes(p)
    else:
        step = depth // 8
        if depth not in (24, 32):
            raise ValueError("unsupported truecolor TGA depth %d" % depth)
        pix = data[off:off + width * height * step]
        if len(pix) != width * height * step:
            raise ValueError("truncated TGA pixel data")
        out = bytearray(width * height * 4)
        if step == 4:
            for i in range(width * height):
                b, g, r, a = pix[i * 4:i * 4 + 4]
                out[i * 4:i * 4 + 4] = bytes((r, g, b, a))
        else:
            for i in range(width * height):
                b, g, r = pix[i * 3:i * 3 + 3]
                out[i * 4:i * 4 + 4] = bytes((r, g, b, 255))
    # Descriptor bit 5: top-left origin; otherwise bottom-left origin.
    if not (desc & 0x20):
        row = width * 4
        out = bytearray(b"".join(bytes(out[y * row:(y + 1) * row]) for y in range(height - 1, -1, -1)))
    return width, height, bytes(out)


def encode_png_rgba(w, h, rgba):
    import zlib

    def chunk(tag, payload):
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )


def write_png(tga_data, out_path):
    width, height, rgba = decode_tga(tga_data)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if Image is not None:
        Image.frombytes("RGBA", (width, height), rgba).save(out_path, format="PNG", optimize=False)
    else:
        out_path.write_bytes(encode_png_rgba(width, height, rgba))
    return width, height


def discover_references(project):
    """Find every asset path the project refers to, including exported cache paths."""
    grp_refs = set()
    ani_refs = set()
    se_refs = set()
    ref_pattern = re.compile(r'res:?/*\s*/(assets/[^"\'\s)]+)')
    ctex_pattern = re.compile(r'res://\.godot/imported/([^"\']+?)\.ctex')

    scan_files = []
    main_scene = project / "main.tscn"
    if main_scene.is_file():
        scan_files.append(main_scene)
    scan_files += list(project.glob("script/**/*.cs"))
    scan_files += list(project.glob("scene/**/*.tscn"))
    scan_files += list(project.glob("assets/**/*.tres"))

    for path in scan_files:
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in ref_pattern.finditer(text):
            rest = match.group(1)
            if rest.startswith("assets/grp/"):
                filename = rest.rsplit("/", 1)[1]
                if rest.lower().endswith(".png"):
                    grp_refs.add(filename)
                elif rest.lower().endswith(".ani"):
                    ani_refs.add(filename)
            elif rest.startswith("assets/se/") and rest.lower().endswith(".wav"):
                se_refs.add(rest.rsplit("/", 1)[1])
        # Calender.tscn still points at an imported cache path directly.
        for match in ctex_pattern.finditer(text):
            name = match.group(1)
            if ".png-" in name:
                grp_refs.add(name.split(".png-", 1)[0] + ".png")

    # VoiceMessageMenu builds these names at runtime.
    for i in range(5):
        grp_refs.add("sys_0720%d.png" % i)
    return grp_refs, ani_refs, se_refs


def find_entry(by_root, by_ic, name):
    if name in by_root:
        return "grp.pak", by_root[name]
    if name in by_ic:
        return "IC/grp.pak", by_ic[name]
    return None, None


def main():
    default_project = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description="Extract local UI assets for wa2_godot from a WHITE ALBUM2 PC game folder."
    )
    parser.add_argument(
        "--game-root",
        required=True,
        type=Path,
        help="PC game folder containing grp.pak, IC/grp.pak, grp/, fon.pak, fnt.pak, and SE.PAK "
             "(with the Chinese patch applied).",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=default_project,
        help="Godot project root (default: parent of this tools directory).",
    )
    parser.add_argument(
        "--out-root",
        type=Path,
        default=None,
        help="Write assets under this root instead of directly into --project-root.",
    )
    args = parser.parse_args()

    project = args.project_root.resolve()
    out = (args.out_root or project).resolve()
    game = args.game_root.resolve()

    for required in ("grp.pak", "IC/grp.pak", "SE.PAK", "fnt.pak", "fon.pak"):
        if not (game / required).is_file():
            raise SystemExit(
                "error: missing %s in game folder %s; install the Chinese patch first" % (required, game)
            )
    override_dir = game / "grp"
    overrides = {p.stem.lower(): p for p in override_dir.glob("*.tga")} if override_dir.is_dir() else {}
    if not overrides:
        raise SystemExit(
            "error: no Chinese-patch TGA overrides found in %s/grp; "
            "this tool expects the Chinese-patched PC game folder" % game
        )

    grp_refs, ani_refs, se_refs = discover_references(project)
    for path in overrides.values():
        grp_refs.add(path.stem + ".png")

    by_root = {e[0]: e for e in read_entries(game / "grp.pak")}
    by_ic = {e[0]: e for e in read_entries(game / "IC" / "grp.pak")}

    (out / "assets" / "grp").mkdir(parents=True, exist_ok=True)
    (out / "assets" / "grp_jp").mkdir(parents=True, exist_ok=True)
    (out / "assets" / "se").mkdir(parents=True, exist_ok=True)
    (out / "assets" / "fonts" / "cn").mkdir(parents=True, exist_ok=True)
    (out / "assets" / "fonts" / "jp").mkdir(parents=True, exist_ok=True)

    missing = []
    grp_written = 0
    for name in sorted(grp_refs):
        base = name[:-4].lower()
        if base in overrides:
            tga = overrides[base].read_bytes()
            w, h = write_png(tga, out / "assets" / "grp" / name)
            print("grp  %-28s <- grp/%s (Chinese patch)  %dx%d" % (name, base + ".tga", w, h))
            grp_written += 1
            continue
        src = base + ".tga"
        pak, entry = find_entry(by_root, by_ic, src)
        if entry is None:
            missing.append(("grp", name))
            continue
        tga = extract(game / pak, entry)
        w, h = write_png(tga, out / "assets" / "grp" / name)
        print("grp  %-28s <- %s/%s  %dx%d" % (name, pak, src, w, h))
        grp_written += 1

    # Japanese counterparts for every image overridden by the Chinese patch.
    jp_written = 0
    for base, override_path in sorted(overrides.items()):
        src = base + ".tga"
        pak, entry = find_entry(by_root, by_ic, src)
        out_name = override_path.stem + ".png"
        if entry is None:
            missing.append(("grp_jp", out_name))
            continue
        tga = extract(game / pak, entry)
        w, h = write_png(tga, out / "assets" / "grp_jp" / out_name)
        print("jp   %-28s <- %s/%s  %dx%d" % (out_name, pak, src, w, h))
        jp_written += 1

    ani_written = 0
    for name in sorted(ani_refs):
        key = name.lower()
        pak, entry = find_entry(by_root, by_ic, key)
        if entry is None:
            missing.append(("ani", name))
            continue
        data = extract(game / pak, entry)
        (out / "assets" / "grp" / name).write_bytes(data)
        print("ani  %-28s <- %s/%s  %d bytes" % (name, pak, key, len(data)))
        ani_written += 1

    se_entries = {e[0]: e for e in read_entries(game / "SE.PAK")}
    se_written = 0
    se_unique = len({name.lower() for name in se_refs})
    for name in sorted(se_refs):
        src = name.lower()
        if src not in se_entries:
            missing.append(("se", name))
            continue
        data = extract(game / "SE.PAK", se_entries[src])
        (out / "assets" / "se" / name).write_bytes(data)
        print("se   %-28s <- SE.PAK/%s  %d bytes" % (name, src, len(data)))
        se_written += 1

    font_written = 0
    for lang, pak_name in (("cn", "fon.pak"), ("jp", "fnt.pak")):
        pak_path = game / pak_name
        entries = {e[0]: e for e in read_entries(pak_path)}
        for src_name, dst_name in (("本体80.tga", "本体80.png"), ("袋影80.tga", "袋影80.png")):
            if src_name not in entries:
                missing.append(("font", lang + "/" + src_name))
                continue
            tga = extract(pak_path, entries[src_name])
            w, h = write_png(tga, out / "assets" / "fonts" / lang / dst_name)
            print("font %-8s %-20s <- %s/%s  %dx%d" % (lang, dst_name, pak_name, src_name, w, h))
            font_written += 1

    if missing:
        print("\nMissing resources:", file=sys.stderr)
        for kind, name in missing:
            print("  %s %s" % (kind, name), file=sys.stderr)
        return 1

    print(
        "\nExtracted %d CN images (%d Chinese overrides), %d JP override images, %d animation files, "
        "%d sounds, %d font images into %s"
        % (grp_written, len(overrides), jp_written, ani_written, se_unique, font_written, out)
    )
    print("Next: run Godot's import (for example `godot --headless --path . --import`) before exporting.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
