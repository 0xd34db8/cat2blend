# cat2blend (Blender 5.0+ Edition)

Blender 5.0+ Extension, GUI importer, and headless CLI tool for Tamsoft `.cat` containers (`.tmd` models, DDS textures, and `.tmo` animations).

## Supported Versions & Tested Games

- **Blender:** `5.0+` (verified headless on Blender `5.1.1`)
- **Tested Games:**
  - *Senran Kagura: Estival Versus* (`.cat` models + `.tmo` motions)
  - *Senran Kagura Burst Re:Newal* (`.tmo` motions via `Motion Only` / `--motion-only`)

## Fork Attribution & Modifications

This repository (`0xd34db8/cat2blend`) is a cross-platform Blender 5.0+ fork of [DeniZka/cat2blend](https://github.com/DeniZka/cat2blend) by **Denis S. Badanin**, retaining the upstream **Apache License 2.0** ([LICENSE](LICENSE)). Original Tamsoft bone tip research was credited upstream to **Random Talking Bush**.

Key modifications from upstream:
- **Standalone Python modules:** Extracted and modernized the complete importer scripts out of `open_meshes.blend` into `scripts/`.
- **Cross-platform paths:** Replaced Linux `/tmp` and hardcoded `/` joins with `pathlib.Path` and `tempfile.gettempdir()`.
- **Blender 5.0+ Slotted Actions:** Replaced removed `action.fcurves`, `action.groups`, and `action.id_root` calls with `bpy_extras.anim_utils` slotted channelbags, bulk `foreach_set("co", ...)` keyframe writes, and a safe `action_slot` / `action_slot_handle` binding helper to avoid a Blender 5.1.1 crash when reassigning auto-bound slots.
- **Blender 4.1–5.1 mesh & shader cleanup:** Removed deprecated `use_auto_smooth` / `auto_smooth_angle` / split-normal calls, migrated vertex colors to `color_attributes`, updated Principled BSDF sockets (`Specular IOR Level`, `Emission Color`, `Emission Strength`, `Alpha`, `Normal`), replaced implicit operator contexts with `bpy.context.temp_override(...)`, and guarded untextured shaders (such as `effect_joint`).
- **`--motion-only` mode:** Added `motion_only=True` filtering in `Catcat` so *Burst Re:Newal* motion `.cat` containers skip mesh and GNF texture parsing.
- **Extension packaging & CLI:** Added `blender_manifest.toml`, `File -> Import -> Tamsoft (.cat)` (`import_scene.tamsoft_cat`), and `import_cat_file(...)` / `cat2blend.py` CLI entrypoints.

## Installation (Blender 5.0+ Extension)

1. Download the release `cat2blend-*.zip` (or build it from source with `blender --command extension build --source-dir . --output-dir dist`).
2. Drag and drop the `.zip` into Blender, or open **Edit -> Preferences -> Get Extensions -> Install from Disk...** and select the `.zip`.
3. Import files via **File -> Import -> Tamsoft (.cat)**.

Sidebar options in the file browser:
- **Motion Only:** Skip mesh and texture parsing (use for motion `.cat` files, especially *Burst Re:Newal*).
- **Action Prefix:** Optional prefix prepended to created Blender Action names (e.g., `ev_`, `brn_`).
- **Use Active Armature:** Bind imported motion actions to the currently active armature when available.

## Headless CLI & Python API

```bash
# Import a model .cat container
blender --background --factory-startup --python cat2blend.py -- path/to/model.cat

# Import motions only with a custom action prefix
blender --background --factory-startup --python cat2blend.py -- path/to/pl01_act.cat --action-prefix brn_ --motion-only

# Run the verification suite against local game files
blender --background --factory-startup --python scripts/verify_import.py -- \
  --ev-model path/to/ev/model/wpn01_L.cat \
  --ev-model path/to/ev/model/pl01_00_L.cat \
  --ev-motion path/to/ev/motion/pl01_act.cat \
  --brn-motion path/to/brn/motion/pl01_act.cat
```

Python API:

```python
from cat2blend import import_cat_file

import_cat_file("path/to/pl01_00_L.cat")
import_cat_file("path/to/pl01_act.cat", action_prefix="ev_", motion_only=True)
```

## Notes on Modular `_L` Rigs & Action Suffixes

- **Rest bone orientation:** `cat2blend` builds bones pointing vertically along `+Z` (resulting in a `+90°` X rest `matrix_local`). When attaching modular child armatures to body bones via a `Child Of` constraint (e.g., face rig to `head`, katana `weapon00` to `weapon_R`, scabbard `weapon01` to `weapon_L`, summons/VFX to `ido`), set the constraint `inverse_matrix` to a `-90°` X rotation (`Matrix.Rotation(-math.pi / 2, 4, 'X')`) with zero local offset. Hair armatures parent directly to the face armature with identity transform.
- **Companion action suffixes:** Motion containers pair base body clips with optional companion `.tmo` entries:
  - `<base>`: Body armature (note: standalone facial clips such as `*_ct_face_*` and `*_headact_*` target the face armature).
  - `_hd`: Face armature
  - `_hr`: Hair armature
  - `_wp00`, `_wp01`, `_wp02`: Weapon / summon armatures (`weapon00`, `weapon01`, `weapon02`)
