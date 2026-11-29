# Project progress log

Last updated: 2026-11-25

This log records the workflow and decisions completed with the user, plus the current implementation state. It is intended to make future work resumable without treating exploratory or unverified steps as completed.

## Goal

Create a command-line workflow that uses Rivals 2 FModel exports to produce per-frame attack hitbox and hurtbox images, then animate those images. The current extension adds the animated 3D character mesh and default skin behind the boxes. The target is useful move documentation similar to frame-data sites: character art/skeleton/hurtboxes behind active hitboxes, with consistent coordinate alignment and descriptive filenames.

The user wants this to work for **all characters**, not just Loxodont. Loxodont is the first character with a GLB skin export and is being used for validation.

## Environment and source assets

- Workspace: `/home/blap/projects/rivals2-skeleton`.
- Game export tree: `Rivals2/Content/Characters/`.
- Root inputs that have existed in this workspace include `Rivals2-Windows.pak` and `Rivals2-5.8.0-0+UE5-5418fa4e.usmap`.
- The usmap is for resolving unversioned property schemas; it is not a substitute for FModel's asset exports and does not by itself provide `.ueanim` files or model textures.
- The project has a Python virtual environment `.venv`. The `cue4parse` CLI was installed there, but its CUE4Parse managed assembly failed to load after a failed .NET build. The observed Python error was `FileNotFoundException` for assembly `CUE4Parse`. A solution-level `dotnet build --output ...` warning (`NETSDK1194`) was also encountered; the user chose to defer this route. Do not report the pak exporter as currently working.
- User has FModel configured for UE 5.8, with a mapping file; model settings discussed include glTF 2.0, highest mesh quality, sockets exported as bones, Nanite LOD selection, PNG/APNG textures, and all material layers. The user found that model exports are currently obtained by right-clicking individual model assets; recursive batch GLB export has not been established.
- The user's final reported override settings were Mesh Format `glTF 2.0`, Mesh Quality `Highest Only`, Socket Format `Bone Sockets as Bones`, LOD setting `Only Nanite LOD`, Texture `PNG/APNG`, and Materials `All Layers`. They successfully obtained the two GLB exports noted below, so the default Loxodont model export is available despite earlier uncertainty about the output directory/settings.
- User had proxy/DNS concerns during .NET setup, then reported GitHub was reachable and disabled their proxy. The assembly build/load problem remained unresolved when that effort was paused.
- The user asked what a `.psa` was and clarified that FModel offered `.uasset` plus `.ueanim` export. The main renderer consumes UEFormat `.ueanim`; no `.psa` is required for it.
- The user tried importing `.uasset`, `.ueanim`, and JSON files into Unreal. The generic JSON import choices (DataTable/CurveTable/FloatCurve/VectorCurve) do not import the skeletal mesh or UEFormat animation as intended. Cooked `.uasset`/`.uexp` package files cannot simply be dragged into a normal Content folder as source assets; use a format-aware importer/exporter or GLB for the current renderer.
- The UEFormat Blender plug-in and Unreal import workflow were discussed, but no successful end-to-end Unreal/Blender validation project was recorded. The current mesh renderer consumes GLB directly in Python, so a UE editor import is not required for PNG generation.

## FModel export workflow

The README covers the current export instructions:

- Export Properties JSON for attack, physics, skeleton, and material-instance assets while preserving the `Content/Characters` tree.
- Export raw `.uasset`/`.uexp` package data separately.
- Export animations as UEFormat `.ueanim`; set FModel's model format to UEFormat for animations.
- Export default skeletal meshes individually as GLB using glTF 2.0 when enabling character mesh rendering.
- Keep FModel's directory structure so object references and animation names resolve.
- The user reviewed the README with Windows readers in mind. The FModel export section and WebM output section were later edited, and a missing space was corrected. The Python setup section includes PowerShell activation and Linux bash/fish activation examples.

The `export_characters_from_pak.py` wrapper exists for future command-line pak extraction and accepts pak, usmap, output, game, package format, CLI path, AES key, and overwrite options. Its README says it is optional and not fully tested. It does **not** create UEFormat animation exports or GLBs; FModel remains the current path for those.

## Frame generation history and current behavior

### Earlier box rendering

- `decode_attack.py` and `rivals2_boxes.py` were developed to inspect cooked packages and render tracks from a JSON file.
- The old `rivals2_boxes.py render boxes.json ...` command failed when `boxes.json` was absent. That script expects an existing JSON track file; it does not synthesize the game data from arbitrary raw package files.
- The workflow moved to `rivals2_move_boxes.py`, which discovers attack JSONs, the main skeleton JSON, physics asset JSON, and matching UEFormat animations itself, then emits per-move outputs.
- The user initially observed that only Loxodont BAir had actual hitbox entries. Moves with no hitbox windows should still be processed; the generator must not filter down to BAir or one character.

### Attack data, animations, and boxes

`rivals2_move_boxes.py` currently:

- Finds attack assets and variants from attack JSON, including grounded/aerial animation references.
- Matches animation references by object path/name against `.ueanim` files below the character's `Animation/` tree.
- Reads UEFormat version 10 `.ueanim` data. It handles ZSTD through the Python `zstandard` package or system `libzstd`, and GZIP where present.
- Samples/interpolates translation, quaternion rotation (slerp), and scale key tracks; composes local bone transforms into world-space bones.
- Uses the reference skeleton pose if a matching `.ueanim` is missing and marks the frame/output as a reference-pose fallback.
- Derives active hitbox windows and move info from attack JSON. Hitboxes are attached to named bones and use sphere/capsule shape behavior, including interpolation-based capsules where supported by the attack attributes.
- Reads PhysicsAsset sphere/capsule elements from `HB_*.json` and attaches hurtbox shapes to animated bones. Hurtbox state changes are also retained as frame events.
- Reads the primary body physics file by matching the attack asset prefix to an `HB_` filename; accessory physics files should not displace the body one.
- Writes one output folder per attack/animation variant. Outputs include PNG frames, `boxes.json`, `info.json`, and `info.md`.
- Filenames are numbered from `0000` (changed from 1-based on 2026-11-26). Current filename form is `RoA2_<Character>_<AttackAsset>_<Variant>_HB_####.png`, e.g. `RoA2_Loxodont_ATT_Lox_Bair_Aerial_HB_0000.png` for the first frame. `info.md` stays 1-based.
- Includes available IASA, landing lag, active-hitbox ranges, and hitbox-set frame information. The user explicitly excluded L-Cancel/autocancel values and subaction index.
- Auto Cancel Window/Lag and Subaction Index were considered from an example stats list, then explicitly dropped because those fields do not appear to exist or be needed for this workflow.
- Uses `--character`, `--all`, `--move`, `--out`, `--show-skeleton`, and `--hide-skeleton`. By default, it can render all attack JSON assets for a character; `--all` walks all supported character directories with attack/skeleton inputs.

### Visual box preferences implemented

- PNGs have a transparent background and no descriptive text printed into the image.
- Skeleton visibility is controllable with `--hide-skeleton`; it is shown by default.
- Hitboxes have an 80% opaque fill (alpha 204) and a 3 px fully opaque outline traced around the whole silhouette (requested 2026-11-26). Sweetspots are purple, sourspots orange, and other hitboxes red/pink.
- Normal/command grabs use purple and hit-grabs use magenta.
- Hurtboxes are independently alpha-composited so overlap builds opacity rather than drawing a single merged translucent mask. ~~The renderer used blue/cyan hurtboxes and darker blue for `NoCollision`.~~ **2026-11-26:** `NoCollision` turned out to be Unreal's physics flag, not gameplay; it is asymmetric on Loxodont. Hurtboxes are now colored by gameplay state from `CD_*.json` HurtboxDefinitions plus ATT `HurtboxStateChanges`, with temporary extra hurtboxes supported. `info.md` gains a "Hurtbox states" section. README has a full state/color legend, and `make_legend.py` renders `images/box_legend.png`: two columns, hitboxes and hurtboxes, each entry explained in plain language, with colors imported from the renderer. Labels are still omitted from frames.
- Previous requests explored hurtbox alpha at 20%, then 70%, then a combined character/hurtbox/skeleton opacity goal of 50%. The user later said to ignore opacity tuning until a working mesh overlay exists. Current state is not that final opacity target: mesh triangles are opaque, skeleton lines and hurtbox fills use 128/255 alpha, and hitboxes are opaque. Revisit only after confirming the mesh/skin appearance is acceptable.

## Animated output (GIF/APNG/WebM)

- `make_attack_gif.py` converts a numbered PNG sequence to GIF, APNG, or WebM. It accepts both descriptive `*_HB_####.png` names and legacy `frame_####.png` names.
- `make_character_gifs.sh` creates one named GIF per move and can recurse all character directories with `--all`. Arguments following the input/output folders are passed through to the GIF script, so flags such as `--no-dither` and `--matte-color 313338` can be placed at the end.
- User reported several GIF issues: alpha made hurtboxes look opaque, color dithering/grain, red shifts on Absa orange frames, and transparent-block artifacts. The GIF encoder was adjusted to use a move-wide palette with reserved semantic colors, explicit binary-alpha handling, full independently decoded frames (`optimize=False`, disposal), and selectable no-dither or matte flattening. GIF cannot retain partial alpha; APNG and WebM can.
- `--no-dither` makes visible pixels opaque, while `--matte-color RRGGBB` composites partial alpha against a matte. These options are mutually exclusive.
- WebM needs `ffmpeg` on PATH. APNG/WebM commands and limitations are in `README.md`.
- An old Pillow `getdata` deprecation warning was reported. The current GIF implementation uses `getcolors`; avoid reintroducing deprecated iteration methods.

## Character mesh and skin progress

### FModel model exports

- User exported and moved two files to `Rivals2/Content/Characters/Loxodont/Skins/Default/`:
  - `SK_Lox_Default.glb` — default Loxodont skeletal mesh.
  - `SK_Lox_DefaultMolten.glb` — molten variant.
- The default GLB is approximately 5.6 MB and the molten GLB approximately 3.0 MB. The default GLB contains one glTF mesh split into seven material primitives: `MI_Lox_DefaultBody`, `MI_Lox_DefaultAxe`, `MI_Lox_DefaultEyes`, `MI_Lox_DefaultTusks`, `MI_Lox_DefaultClothing`, `MI_Lox_DefaultBracer`, and `MI_Cha_HerbivoreMouth`. Thus axe, tusks, clothing/belt region, eyes, and body geometry are in the GLB; they are not separate missing GLB models for the default Loxodont mesh.
- Default GLB has 180 skin joints. The Loxodont reference skeleton JSON has 182 entries; 180 GLB joint names match the reference skeleton. The two reference-only helper bones are `MainSystem` and `MotionSystem`.
- BAir, DAir, and NAir UEFormat files each contain 182 bone tracks and their attack JSONs refer to the matching aerial animations. Example BAir metadata: 45 animation frames at approximately 61.36 source FPS.
- ~~Rest joint positions match after mapping Unreal `(X,Y,Z)` to GLB `(Z,X,Y)`.~~ **Corrected 2026-11-26:** that mapping was wrong. Only centerline bones matched; left/right bones were mirrored (Hip_R off 0.44 m, Wrist_R 1.9 m). That mirroring caused the "axe head folded in half" artifact, because AxeHeadFront_M and AxeHeadRear_M swapped sides. Fitting all 180 joints gives GLB = Unreal (X, Z, Y) exactly: 0 position error, identity rotation residual, so FModel's GLB and bind pose are correct. The fixed `ue_world_to_gltf` makes reference-pose skin matrices identity (max deviation 7e-7).
- **Also fixed 2026-11-26:** the mesh z-buffer and flat painter kept the *farthest* surface, showing the far side of the body through the near side. This is also why textured frames looked dark: the lit side was hidden.
- **Also fixed 2026-11-26:** attack data's `Root` bone was aliased to `Root_M` (the rotated pelvis control). It now resolves to `Group`, the origin at the feet. This moved every Root-attached hitbox for all characters, about 700 attributes. For example, Lox Dair's Low/Mid now stack vertically instead of side by side.
- **Camera, 2026-11-26:** default is 90° in all modes. Evidence: Root offsets use X (301 of 422) and Z (418), almost never Y (5); Lox faces +X in Run and FAir and turns 3/4 toward +Y in Idle. The old box-only 0° view looked along the depth axis.

### Mesh renderer

- `rivals2_move_boxes.py` has `--show-character` to render the default GLB mesh beneath skeleton and box overlays.
- `--skin-textures` and the singular alias `--skin-texture` imply `--show-character`.
- The GLB does not contain the game-rendered final skin as a simple base-color texture. Its exported base-color image slots are mostly CM/color-region masks; the actual Rivals 2 material setup uses material instance properties, a selected color palette, normal maps, and custom Unreal shader functions/curve data.
- `--skin-textures` uses each material's `ColorRegionMask`/diffuse mask and `MI_*.json` properties, prefers `Data/Palettes/Neutral/CS_*.json`, follows its reference to the associated `PS_*.json` named palette definitions, and applies exported normal maps using a basic banded-lighting approximation. The mask-slot offset was corrected after the first output looked mostly gray with arbitrary red/orange regions. Palette discovery is data-driven per character; do not add a Loxodont-only color lookup. Dynamic selection of a non-neutral palette has not been implemented.
- The renderer now uses a custom NumPy CPU triangle rasterizer with UV sampling and a depth buffer for textured skin. It was originally a per-triangle Python loop: a 50-frame Loxodont BAir export took two to three and a half minutes. On 2026-11-26 it was vectorized (all triangles at once, then deferred shading), and the same export takes about 10 s; all of Loxodont textured renders at about 7 frames/s.
- The `T_Lox_Default_Neutral_CSP.png` image was inspected. It is a finished 2D character-select portrait, not a UV skin map. It is a visual target/reference and cannot be applied directly to a changing 3D pose. It shows the expected full character presentation but does not supply textures for the skinned GLB.
- The custom shader is **not fully reproduced**. Current normal shading is a basic approximation; game-authentic toon shading, all palette/shader behavior, outlines, and some fine detail are still missing. The user reports the result can still look gray/orange and unlike the portrait. Do not claim exact skin rendering is complete.
- Existing exports include material JSON, per-material `_CM`, `_N`, and `_ORMS` textures, `CS_`/`PS_` palette data, shared `CA_Cha_Standard` curve atlas, shading curve assets, and the `MAT_Cha_Standard` source package files. It has not been established that FModel can export an evaluated/baked game material, nor that the current code correctly recreates all those material functions. No single missing model geometry asset was identified.

## Current usage

From the project root (and with the project venv active):

```bash
python rivals2_move_boxes.py --character Loxodont --move ATT_Lox_Bair
python rivals2_move_boxes.py --character Loxodont --move ATT_Lox_Bair --hide-skeleton
python rivals2_move_boxes.py --character Loxodont --move ATT_Lox_Bair --show-character
python rivals2_move_boxes.py --character Loxodont --move ATT_Lox_Bair --skin-texture
python rivals2_move_boxes.py --all --out Rivals2/HitboxFrames
./make_character_gifs.sh --all Rivals2/HitboxFrames Rivals2/GIFs --no-dither
```

`--skin-texture`/`--skin-textures` currently reads the default mesh at `Skins/Default/SK_*_Default.glb`. Export a matching default GLB and the FModel material JSON/texture/palette inputs for any additional character. If no GLB exists, box-only generation remains available.

## Current verification status

- Generated and visually inspected 50 Loxodont BAir frames with the flat mesh overlay, palette-mask material coloring, and most recently normal-map/banded-shading support. Temporary outputs were written under `/tmp/lox_bair_overlay`, `/tmp/lox_bair_rotated`, `/tmp/lox_bair_skinned`, `/tmp/lox_bair_palette_fix`, and `/tmp/lox_bair_normalmap`; these are verification scratch outputs, not tracked artifacts.
- The palette+normal-map render ran successfully for all 50 frames in the last verification. `python rivals2_move_boxes.py --help` showed both `--skin-textures` and `--skin-texture`; `git diff --check` passed.
- No comprehensive test suite has been run. **2026-11-26:** pak extraction was rewritten as our own C# exporter (`tools/pak_exporter`) plus `export_characters_from_pak.py setup|export|check`. `check` is verified. The build and export still need a first run by the user, since the assistant's sandbox blocked building third-party code.
- Current working-tree changes: `rivals2_move_boxes.py`, `requirements.txt` (NumPy added), `README.md`, and the newly created `AGENTS.md`/`progress.md`; all are uncommitted.

## Suggested next work

1. Improve model material fidelity: determine correct mapping of each per-material mask region to named color palette slots across characters; inspect all material/palette exports rather than relying on fallbacks.
2. Evaluate the normal map green-channel convention and whether the coordinate/tangent basis produces correct per-pixel detail.
3. Recreate the shared material's toon curve, lighting, and outline behavior using `CA_Cha_Standard`/`CC_Cha_*` exports, or establish a reliable Unreal material-bake/export route.
4. Make textured rendering faster before suggesting all-character/all-move runs.
5. Compare model-only frames with box overlays so missing-looking axe/tusks/belt can be distinguished from camera orientation, pose, occlusion by boxes, or material rendering.
6. Once the mesh is convincing, revisit the user's requested layer opacity (skin+skeleton+hurtboxes about 50%, hitboxes full opacity) and verify GIF behavior on multiple characters.
7. Investigate a reliable recursive GLB export workflow from FModel if the user wants all characters; current observed manual process exports model assets individually.
8. Validate the new batch exporter: `setup`, then `export --character Loxodont --out /tmp/pakcheck`, then compare against the FModel exports.

