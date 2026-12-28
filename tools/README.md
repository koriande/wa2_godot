# Local asset extraction

`wa2_godot` does not contain WHITE ALBUM2 game data. Its Godot scenes reference a
small set of project-local textures, bitmap fonts, and sound effects that must
be extracted from a legally obtained PC copy of the game before the project can
render its UI. The game's PAK files (scripts, backgrounds, voices, movies, etc.)
are not extracted here; they are read directly from the game folder at runtime.

## Requirements

- Python 3.9 or newer. Pillow is recommended (`python3 -m pip install pillow`),
  but the script also has a slower Python-only TGA-to-PNG fallback.
- A PC game folder with the Chinese patch installed. The tool needs these files
  in that folder:

  - `WA2.exe` or `WA2_chs.exe` (for the original application icon)
  - `grp.pak` and `IC/grp.pak`
  - `SE.PAK`
  - `fnt.pak` (Japanese bitmap fonts)
  - `fon.pak` (Chinese bitmap fonts)
  - `grp/*.tga` (the Chinese patch's bitmap overrides)

## Usage

Run from the repository root:

```bash
python3 tools/extract_assets.py --game-root "/path/to/【PC】白色相簿2"
```

The script writes into the project's ignored `assets/` directories:

```text
assets/grp/        referenced shared images + Chinese-patch bitmap overrides + .ani files
assets/grp_jp/     Japanese versions of the referenced Chinese-patch bitmap overrides
assets/icon/       original application icon from WA2.exe / WA2_chs.exe
assets/fonts/cn/   Chinese bitmap fonts
assets/fonts/jp/   Japanese bitmap fonts
assets/se/         system sound effects
```

Use `--out-root` if you want to stage the files somewhere else, or
`--project-root` if you run the tool from another directory.

After extraction, let Godot import the files:

```bash
godot --headless --path . --import
```

On desktop, the game asks for the game folder at first launch and stores the
selection in `user://wa2_paths.cfg`.

## Building releases

Release builds use the project's export presets. After extracting the local
assets, build one or more presets with:

```bash
python3 tools/build.py --list
python3 tools/build.py macOS_cn macOS_jp
python3 tools/build.py android_cn android_jp
python3 tools/build.py windows_cn
```

`--all` builds every preset. The script looks for the Godot 4.7 editor
executable automatically; set `GODOT` or pass `--godot /path/to/Godot` if it is
not in a standard location. Android and Windows builds additionally require
the matching Godot export templates and platform SDKs.

Output files are written to the paths configured in `export_presets.cfg`:

```text
build/wa2_godot_<lang>_macos_arm64.dmg
build/wa2_godot_<lang>_android_arm64.apk
build/wa2_godot_<lang>_windows_x86_64.zip
```

The macOS presets target **arm64**. If you need a universal macOS build,
rebuild the WMV plugin and FFmpeg for x86_64 as well and change the macOS
presets' architecture and output names yourself.

For macOS, the build script exports directly to a `WHITE ALBUM2.app` bundle,
sets its Info.plist display name, re-signs it, and packages the DMG. Use
`tools/build.py` for macOS releases; exporting a DMG directly from the Godot
editor would use the internal project name `wa2.app` instead.

Do not commit the extracted files or `build/` outputs: the repository's
`.gitignore` excludes them, and original game assets remain subject to their
respective rights holders.
