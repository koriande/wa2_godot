#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Extract the local UI assets needed by wa2_godot from the original WA2 PC game.

The game's own data (PAKs and the movie files) is read at runtime from a
user-selected PC game folder.  This tool creates the Godot-side assets that
must live inside the project because scenes reference them directly:

  assets/grp/*.png        shared images and Chinese-patch overrides
  assets/grp/*.ani        referenced animation descriptors
  assets/grp_jp/*.png     Japanese versions of the referenced patch-overridden images
  assets/icon/wa2_icon.png original application icon from WA2.exe/WA2_chs.exe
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


def _decode_icon_dib(blob, width, height):
    """Decode a 32-bit bottom-up DIB icon image to RGBA bytes."""
    if len(blob) < 40:
        raise ValueError("icon DIB too short")
    header_size = struct.unpack_from("<I", blob, 0)[0]
    if header_size < 40:
        raise ValueError("unsupported icon DIB header")
    bw, bh = struct.unpack_from("<ii", blob, 4)
    _planes, bit_count, compression = struct.unpack_from("<HHI", blob, 12)
    if bw <= 0 or bh <= 0 or compression != 0 or bit_count != 32:
        raise ValueError("unsupported icon bitmap format (expected 32-bit BI_RGB)")
    if bw != width or height <= 0:
        raise ValueError("icon size mismatch")
    row_stride = width * 4
    pixel_offset = header_size
    if len(blob) < pixel_offset + row_stride * height:
        raise ValueError("truncated icon bitmap")
    rgba = bytearray(width * height * 4)
    for y in range(height):
        src_row = pixel_offset + (height - 1 - y) * row_stride
        for x in range(width):
            b, g, r, a = blob[src_row + x * 4:src_row + x * 4 + 4]
            dst = (y * width + x) * 4
            rgba[dst:dst + 4] = bytes((r, g, b, a))
    return bytes(rgba)


def extract_executable_icon_png(exe_path):
    """Return (png_bytes, width, height) for the largest icon in a PE executable."""
    data = Path(exe_path).read_bytes()
    if data[:2] != b"MZ":
        raise ValueError("not a PE executable")
    pe = struct.unpack_from("<I", data, 0x3c)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("not a PE executable")
    num_sections = struct.unpack_from("<H", data, pe + 6)[0]
    optional_size = struct.unpack_from("<H", data, pe + 20)[0]
    optional = pe + 24
    magic = struct.unpack_from("<H", data, optional)[0]
    if magic == 0x10B:
        data_dir = optional + 96
    elif magic == 0x20B:
        data_dir = optional + 112
    else:
        raise ValueError("unknown PE optional header")
    rsrc_rva, _rsrc_size = struct.unpack_from("<II", data, data_dir + 2 * 8)
    if rsrc_rva == 0:
        raise ValueError("executable has no resource section")

    sections = []
    section_table = optional + optional_size
    for i in range(num_sections):
        off = section_table + i * 40
        vsize, vaddr, rawsize, rawptr = struct.unpack_from("<IIII", data, off + 8)
        sections.append((vaddr, vsize, rawptr, rawsize))

    def rva_to_offset(rva):
        for vaddr, vsize, rawptr, rawsize in sections:
            if vaddr <= rva < vaddr + max(vsize, rawsize):
                return rawptr + (rva - vaddr)
        raise ValueError("resource RVA outside sections")

    base = rva_to_offset(rsrc_rva)

    def directory_entries(offset):
        count_named, count_id = struct.unpack_from("<HH", data, base + offset + 12)
        result = []
        for i in range(count_named + count_id):
            name, sub = struct.unpack_from("<II", data, base + offset + 16 + i * 8)
            result.append((name, sub))
        return result

    def resource_type(type_id):
        found = {}
        for name, sub in directory_entries(0):
            if name != type_id:
                continue
            type_dir = sub & 0x7FFFFFFF
            for resource_id, sub2 in directory_entries(type_dir):
                if not (sub2 & 0x80000000):
                    continue
                resource_dir = sub2 & 0x7FFFFFFF
                for _lang, sub3 in directory_entries(resource_dir):
                    if sub3 & 0x80000000:
                        continue
                    entry_offset = base + (sub3 & 0x7FFFFFFF)
                    rva, size = struct.unpack_from("<II", data, entry_offset)
                    raw = rva_to_offset(rva)
                    found[resource_id] = data[raw:raw + size]
                    break
        return found

    icons = resource_type(3)       # RT_ICON
    groups = resource_type(14)     # RT_GROUP_ICON
    if not icons or not groups:
        raise ValueError("no icon resources found")
    group = groups[min(groups)]
    _reserved, _type, count = struct.unpack_from("<HHH", group, 0)
    best = None
    for i in range(count):
        w, h, _colors, _res, _planes, bits, _size, icon_id = struct.unpack_from(
            "<BBBBHHIH", group, 6 + i * 14
        )
        blob = icons.get(icon_id)
        if blob is None:
            continue
        w, h = w or 256, h or 256
        if best is None or w * h > best[0]:
            best = (w * h, w, h, bits, blob)
    if best is None:
        raise ValueError("icon group references no icon images")
    _area, width, height, _bits, blob = best
    if blob[:8] == b"\x89PNG\r\n\x1a\n":
        return blob, width, height
    rgba = _decode_icon_dib(blob, width, height)
    return encode_png_rgba(width, height, rgba), width, height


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
    exe_path = None
    for candidate in ("WA2_chs.exe", "WA2.exe"):
        if (game / candidate).is_file():
            exe_path = game / candidate
            break
    if exe_path is None:
        raise SystemExit(
            "error: WA2.exe or WA2_chs.exe is required to extract the application icon"
        )
    override_dir = game / "grp"
    overrides = {p.stem.lower(): p for p in override_dir.glob("*.tga")} if override_dir.is_dir() else {}
    if not overrides:
        raise SystemExit(
            "error: no Chinese-patch TGA overrides found in %s/grp; "
            "this tool expects the Chinese-patched PC game folder" % game
        )

    grp_refs, ani_refs, se_refs = discover_references(project)
    referenced_bases = {name[:-4].lower() for name in grp_refs}
    used_overrides = {base: path for base, path in overrides.items() if base in referenced_bases}

    by_root = {e[0]: e for e in read_entries(game / "grp.pak")}
    by_ic = {e[0]: e for e in read_entries(game / "IC" / "grp.pak")}

    (out / "assets" / "grp").mkdir(parents=True, exist_ok=True)
    (out / "assets" / "icon").mkdir(parents=True, exist_ok=True)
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

    # Japanese counterparts only for referenced images overridden by the Chinese patch.
    jp_written = 0
    for base, override_path in sorted(used_overrides.items()):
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

    icon_written = 0
    try:
        icon_png, icon_w, icon_h = extract_executable_icon_png(exe_path)
    except Exception as error:
        missing.append(("icon", "%s (%s)" % (exe_path.name, error)))
    else:
        (out / "assets" / "icon" / "wa2_icon.png").write_bytes(icon_png)
        print("icon %-28s <- %s  %dx%d" % ("wa2_icon.png", exe_path.name, icon_w, icon_h))
        icon_written = 1

    if missing:
        print("\nMissing resources:", file=sys.stderr)
        for kind, name in missing:
            print("  %s %s" % (kind, name), file=sys.stderr)
        return 1

    print(
        "\nExtracted %d CN images (%d Chinese overrides), %d JP override images, %d animation files, "
        "%d sounds, %d font images, %d icon into %s"
        % (grp_written, len(used_overrides), jp_written, ani_written, se_unique, font_written, icon_written, out)
    )
    print("Next: run Godot's import (for example `godot --headless --path . --import`) before exporting.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
