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
assets/grp/        shared images + Chinese-patch bitmap overrides + .ani files
assets/grp_jp/     Japanese versions of the Chinese-patch overlapped bitmaps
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

Then run or export the project with Godot 4.7 .NET. On desktop, the game asks
for the game folder at first launch and stores the selection in
`user://wa2_paths.cfg`.

Do not commit the extracted files: the repository's `.gitignore` excludes them,
and original game assets remain subject to their respective rights holders.
