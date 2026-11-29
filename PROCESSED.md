# PROCESSED.md: hand-off notes for future Claude sessions

Written 2026-11-26 after re-reading the whole workspace. It records what this project is, how it got here, and the actual state of the code and data on disk. When it disagrees with `progress.md`, this file was checked against the disk later. `AGENTS.md` holds the binding rules. `README.md` is the user-facing guide. `progress.md` is the detailed decision log.

## 1. Why this exists

This is for a **Rivals of Aether 2 community wiki**. Players want frame-by-frame visuals of each move's hitboxes and hurtboxes so they can see how moves interact. Fan sites have done this for other platform fighters; the explicit style reference is rukaidata's Project+ pages (e.g. `rukaidata.com/P+/Ice Climbers/subactions/AttackAirF.html`): one image per frame plus a stats/hitbox summary.

We do not hand-author anything. The pipeline is:

1. The user extracts game data from `Rivals2-Windows.pak` with **FModel**, using the `.usmap` mapping file because the game uses unversioned UE 5.8 properties.
2. Our Python scripts walk every character and every move.
3. For each move they write transparent per-frame PNGs, `boxes.json`, `info.json`, and `info.md`.
4. A second step turns each PNG sequence into a GIF, APNG, or WebM.

The user works in fish, likes CLI workflows, and wants flags explained. **Run all Python through the project venv, `.venv/bin/python`, never system `python3`.** That was an explicit instruction on 2026-11-26.

## 2. How we got here (timeline)

| Date | What happened |
|---|---|
| 11-22 | `.gitignore`. Then `decode_attack.py`: a heuristic binary parser of cooked `.uasset`/`.uexp` that pulled Startup/Active/Recovery ints and checked them against Dragdown Wiki values for Lox Bair/Bthrow/Dair. `lox.json` (untracked) is its output. |
| 11-22 | `rivals2_boxes.py`: a package and `.usmap` inspector plus a renderer for a *pre-existing* box-track JSON. It was a dead end for generation, because decoding cooked physics and animation by hand was too much. |
| 11-22 | Pivot: let FModel export **Properties JSON** and **UEFormat `.ueanim`** animations instead of decoding binaries. A full Characters export now lives in `Rivals2/Content/Characters/` (~7 GB). |
| 11-22/23 | We tried the CUE4Parse/Python.NET pak exporter (`export_characters_from_pak.py`). The .NET assembly failed to load (`FileNotFoundException: CUE4Parse`, `NETSDK1194`). The user deferred it, and it remains unvalidated. |
| 11-23 | Commit "Initial pass of working output": `rivals2_move_boxes.py` (box-only, ~810 lines), `make_attack_gif.py`, `make_character_gifs.sh`. An `--all` run generated frames for every character between ~10:54 and 11:10. GIF artifacts got fixed: a shared move palette, binary alpha, `--no-dither`/`--matte-color`, and no partial-frame optimization. |
| 11-23 | README written for Windows/FModel users, with the `images/FModel_Selection.png` screenshot. Last commit `b55755b`. |
| 11-23 → 11-25 | **Uncommitted** mesh work (+421 lines in `rivals2_move_boxes.py`): a GLB reader and skinning, `--show-character`, `--skin-textures`, a default 90° camera rotation in mesh mode, a NumPy z-buffer rasterizer, CM-mask palette baking via `CS_`→`PS_` JSON, and normal maps with banded light. Validated only on Loxodont BAir, with scratch output under `/tmp/lox_bair_*`. |
| 11-25 | `AGENTS.md` and `progress.md` written (both untracked). A partial Wrastor re-render ran at 17:25 (see §5). |

## 2b. 2026-11-26 session: mesh, axis, and Root fixes (read this)

The user asked why Loxodont's axe head rendered "folded in half" and whether FModel or our code was at fault. **The code was at fault, and FModel's export is correct and complete.** Fixes, all in `rivals2_move_boxes.py`:

1. **GLB axis mapping.** The old mapping, GLB = (UE Y, UE Z, UE X), is a rotation, so it mirrored the posed skeleton against the mesh. Centerline bones lined up; left/right bones and the AxeHeadFront_M/AxeHeadRear_M pair swapped sides. The correct mapping is GLB = (UE X, UE Z, UE Y), a Y↔Z reflection, now in `UE_TO_GLTF_BASIS` / `gltf_to_ue_cm`. **Regression check:** reference-pose skin matrices (`ue_world_to_gltf(ref) @ inverse_bind`) must be identity, and are, to 7e-7. The diagnostic scripts are `/tmp/lox_axe/bind_check2.py` and `/tmp/lox_axe/fit_basis.py` (scratch, may be gone).
2. **Depth inverted.** Both the z-buffer and the painter's sort kept the farthest surface. The camera forward is (cos θ, sin θ) with θ = −rotation; depth is now the negated distance along it.
3. **`Root` ≠ `Root_M`.** No skeleton has a `Root` bone, yet about 700 hitbox attributes across all characters use it. It is the character origin, which in the skeleton is the top `Group` bone: at the origin with identity rotation in every animation. `Root_M` is the pelvis, ~96 cm up with a 120°-rotated frame, so it turned Z offsets sideways. **Every Root-attached hitbox in existing output is misplaced.**
4. **Camera default is 90° everywhere.** `Root` offsets use X/Z, almost never Y, so the gameplay plane is Unreal X-Z with the camera on +Y. The old box-only 0° view looked down the depth axis (e.g. Lox Ftilt's axe at X = +276 drew on top of the body). **All 5 GB of existing `HitboxFrames` is wrong for the wiki on both counts and must be regenerated.**
5. **Hitbox style** (user request): 80% fill (alpha 204) plus a 3 px opaque outline traced from an eroded mask.

The model export audit found nothing missing. The GLB holds all 7 material primitives with 180 joints matching the skeleton, and has no morph targets. All CM/N/ORMS/M textures are present. `CA_Cha_Standard` was exported as `.hdr`. `RT_SmokeScreen` is a runtime render target and has nothing to export.

Lox **Dair faces the camera** (head yaw ~85°), and that is the animation, not a bug. Many moves rotate the character; the stage-plane projection is what matters for boxes.

The user also changed the `--show-skeleton`/`--hide-skeleton` flags so that `--hide-skeleton` is `store_true` into `show_skeleton`. That inverts them, so `--hide-skeleton` currently does nothing. I flagged it and didn't touch it.

## 3. Pipeline map

```
FModel export (manual, user does it)
  Rivals2/Content/Characters/<Char>/
    Attacks/ATT_*.json            → windows, HitboxWindows, HitboxAttributes, IASA, landing lag
    HB_*.json                     → PhysicsAsset spheres/capsules = hurtboxes
    Animation/*Skeleton.json      → reference skeleton (bone names, parents, ref pose)
    Animation/**/AN_*.ueanim      → per-bone keyframes (UEFormat v10, ZSTD/GZIP)
    Skins/Default/SK_*_Default.glb (optional, manual per-model export) + MI_*.json, *_CM/_N PNGs,
    Skins/Default/Data/Palettes/<Name>/CS_*.json → PS_*.json (named color slots)
        │
        ▼
rivals2_move_boxes.py  (one output dir per attack × Grounded/Aerial variant)
  Rivals2/HitboxFrames/<Char>/<ATT_name>_<Variant>/
    RoA2_<Char>_<ATT_name>_<Variant>_HB_####.png   (from 0000 since 11-26; info.md stays 1-based; transparent, no text)
    boxes.json  info.json  info.md
  Rivals2/HitboxFrames/<Char>/required_animation_ueanim.txt, missing_animation_ueanim.txt
        │
        ▼
make_character_gifs.sh [--all] IN OUT [flags]  →  make_attack_gif.py per move dir
  Rivals2/GIFs/<Char>/<ATT_name>_<Variant>.gif   (or --format apng/webm; webm needs ffmpeg)
```

### How `rivals2_move_boxes.py` works (the core; read it before editing)

- **Discovery** (`main.discover`): a character qualifies if it has `Attacks/ATT_*.json` and `Animation/*Skeleton.json`. The body `HB_*.json` is the one whose name starts with the attack prefix (e.g. `ATT_Lox_*` → `HB_Lox`). With `--all`, folders that don't qualify are skipped with a message.
- **Module globals** `CHAR`, `ATTACKS`, `PHYSICS`, `SKELETON` are reassigned per character inside `main()`. Many functions read them implicitly. Be careful when refactoring.
- **Variants**: `GroundedAnimation` / `AerialAnimation` refs become `_Grounded` / `_Aerial` folders. A move with neither ref becomes `_Default` and uses the reference pose.
- **Animation**: `.ueanim` is resampled from its source fps (~61.36 for Lox BAir) to 60 game fps. Tracks are lerp/slerp interpolated, then composed into world transforms. A missing `.ueanim` falls back to the reference pose, and `boxes.json` gets `pose_warning`.
- **Frame timing**: frames are gameplay frames (`WindowLengthFrames`, windows in list order); `AnimationStartFrame` / `AnimationLengthFrames` say which part of the animation plays in each window, stretched to fit. `HitboxWindows.LengthInFrames == 0` means "active until the end of the window".
- **Hitboxes**: they attach to `OffsetBoneName` or `BoneName` plus `Offset`. `InitialInterpolationMode` Auto/Manual turns a circle into a capsule from the previous frame or from a manual point. `"Root"` is aliased to `"Root_M"`.
- **Hitbox colors**: name-inferred sweet is purple `(213,0,249)` and sour is orange `(255,176,0)`. Other hitboxes are red `(255,23,68)`. HitResponse grab is violet `(170,45,255)` and hitgrab is magenta `(255,0,200)`. Hitboxes have an 80% fill and an opaque outline.
- **Hurtboxes**: spheres and capsules on animated bones, colored by **gameplay state**, composited separately so overlaps stack. There are three sources:
  - The body capsules come from the physics asset that `CD_<Char>.json` names in `HurtboxesPhysicsAsset`. If it names none, the code guesses from the `HB_*` filename.
  - `CD_<Char>.json` `HurtboxDefinitions` hold per-hurtbox default states and temporary spheres/capsules placed relative to `Root`.
  - ATT `Windows[].HurtboxStateChanges` change states during a move.

  The physics `CollisionEnabled` flag is not used for color: on Loxodont it's QueryAndPhysics on the left limbs and NoCollision on the right, so it's a physics/ragdoll setting. Kragg and Ranno have a few state changes naming hurtboxes that are defined nowhere in the export; those are dead references, and the code skips them. Gouie has two CD files, so discovery prefers `CD_<Folder>.json`.
- **Fixed 2026-11-26, frame numbering** (it was an open bug): PNG frames now follow gameplay frames and the animation is stretched per window, confirmed in training on Zetterburn Fspecial. Before, PNG frames followed the animation timeline (`AnimationStartFrame`), while `info.md` hitbox stats followed gameplay frames (cumulative `WindowLengthFrames`). 155 of 586 moves differ, e.g. Absa Nair's 6-frame startup uses 8 animation frames, and Gouie Nspecial's Inhale hurtbox shows "13" against hitboxes "16" for the same window. The fix is to lay frames out by gameplay window length and time-scale the animation inside each window, which needs a decision on how branch windows (`NextWindowStringTableKey`) appear.
- **Camera**: an orthographic side view that fits the union of all frames. The scale is constant per move. The default is 90° in every mode, which shows the gameplay X-Z plane (see §2b). One `camera` dict feeds every layer, and alignment depends on that.
- **Info**: `info.json`/`info.md` hold IASA (the minimum across windows), Landing Lag, active-frame ranges, and hitbox sets. The user **explicitly excluded** L-cancel/autocancel and subaction index.
- **Mesh** (`GLBCharacter`, uncommitted): it reads the GLB itself, with no external libs. It maps Unreal cm (X,Y,Z) to glTF meters (Y,Z,X). It does linear-blend skinning using GLB inverse binds and our animated UE world pose. Without textures, painter-sorted flat polygons are drawn with arbitrary neutral colors.
- **Skin textures**: `--skin-textures` decodes the CM mask's RGB bits into a slot id (1–7) and maps it to the MI params `CustomColor0/1/2/X/3/4/5`. Each MI default hex is swapped for the matching named color in the `PS_` palette. It prefers the `Neutral` palette, and choosing another palette is not implemented. A per-triangle Python loop rasterizes with a z-buffer and UVs, a DirectX→GL green flip on normal maps, and 3-band lighting. This takes ~2 min for 50 frames.

## 4. Other files

- `make_legend.py`: draws `images/box_legend.png`, a two-column legend with hitboxes on the left and hurtboxes on the right, each explained in plain language. It imports colors, alphas, `composite_box`, and `hurtbox_outline_color` from the renderer. The explanations are `LEGEND_ENTRIES` in this file, and entries marked * are inferred meanings.
- `make_attack_gif.py`: needs exactly one naming pattern per folder (`frame_####` *or* `*_HB_####`). GIF uses a move-wide palette with reserved semantic colors at fixed indices. `--dither` is the default, and `--no-dither` and `--matte-color RRGGBB` are mutually exclusive alternatives. APNG and WebM keep partial alpha.
- `make_character_gifs.sh`: bash. Pass `--all` first. Any arguments after IN and OUT pass through to the GIF script. The README TODO wants a Windows equivalent.
- **Hitbox fixes (2026-11-26, from the user's training-mode checks):** (1) Clairen tippers (`SpecialEffect` TipperStun/AutoTipperOnly) get their own light-blue `HITBOX_FILL_COLOR_TIPPER`, because training colors them; training shows no sweet/sour (ours is name-inferred, kept on purpose). (2) Hitbox activity is clipped to its window: 70 entries in 26 moves listed more frames than their window (Clairen Dtilt 3 vs 2). (3) `ManualPermanent` hitboxes (100) are now capsules, not circles, and `UseCurrentFrameForInterpolation` is respected. (4) PNG names start at `_HB_0000`; info.md stays 1-based. (5) Hitboxes sweep from their previous position on every non-first active frame (`sweep_hitboxes`); InitialInterpolationMode only shapes the first frame. (6) Articles: non-projectile spawned articles (Galvan claws, Clairen QuickSlash, Slade hooks, Lox lava bursts, ...) are simulated with their own windows, velocity, skeleton, animation, hitboxes and default-skin mesh; projectiles were added the same day, with `article_rules.json` (`switch`/`existing` rules, added as needed) for code-driven behavior such as Absa's cloud. Past the move's end, frames extend only until article hitboxes last appear or change (max 10); info.md gives full per-hitbox article ranges from the simulation. Each move folder has `active_frames.txt` listing the PNGs that matter. Projectile hits are yellow (`HITBOX_FILL_COLOR_PROJECTILE`), as in training. PNG frames follow gameplay frames (the old frame-numbering bug, fixed). `run_remote_render.py` renders on the Mac Studio over SSH (push, venv, render, pull; tested on Zetterburn, pixel-identical output). Hitbox placement fix: `BoneName` is the attach bone and `OffsetBoneName` only the offset's axes (about 250 hitboxes had been misplaced, e.g. Absa Bair's sweetspot). Incremental re-rendering: the pipeline re-renders only moves whose input hashes changed (`render_inputs.json`; `--full-render`/`--clean` to force). Mappings can now be generated with UsmapGen (`export_characters_from_pak.py usmap`, pipeline `usmap` step, newest `.usmap` is the default); Kertic's file is stale for enums. The pipeline report lists skipped moves and missing animations. User-editable settings moved to `render_settings.json` (colors, alphas, tipper effects, article extra frames, Notes defaults, pipeline skips); `article_rules.json` has article rules; both un-ignored in .gitignore. info.md/info.json now carry full per-hitbox stats (damage, knockback, angle, effect, radius, non-default extras) for character and article hitboxes. The exporter now exports every default-skin `AN_*` and `Skins/Default/**/SK_*` mesh; on 2026-11-26 I exported the missing ones into the project with a /tmp build: 508 anims (including the ACL attack anims that had been missing for Absa/Galvan/Gouie/LaReina/Slade) and 503 mesh objects, adding files only.
- `run_pipeline.py` (2026-11-26): the whole update pipeline (setup → export per kind → check → render per character → optional gifs), with a timed report in `Rivals2/PipelineReports/<date_time>/`. Tested on Loxodont into /tmp with `--keep-existing --gifs`: export 1.6s (all skipped), render 15m20s for 35 moves and 3544 frames (3.9 frames/s, box-only, one job, 8-CPU host), GIFs 27s. So a full roster with one job is roughly 4-5 hours; use `--jobs`. Later the same day: a live progress display (TTY only), exporter `--progress` lines, an automatic `setup` when the exporter source is newer than its build, Ctrl+C handling that kills the children, and `--skin-textures` on by default at the user's request (`--no-skin-textures` for boxes only). An isolated test in a /tmp project copy with the fixed exporter exported Loxodont completely (399 json, 151/151 anims, mesh, textures) in 4.5s. It relies on the renderer's `<path>: N frames` and `rendered N PNG frames across M move variants` print lines, and on the exporter's `[kind] ...` summary lines.
- `export_characters_from_pak.py` (rewritten 2026-11-26): `setup` / `export` / `check` around our own C# exporter `tools/pak_exporter/Program.cs`, built against CUE4Parse source pinned to `5bc69da` with ProjectReferences. One run exports JSON for every package, `.ueanim` animations, default-skin `.glb` meshes with materials, and T_ textures, all under the FModel layout. `check` is tested. **The build and export are untested:** the sandbox denied building third-party code, so the user runs `setup`. Things to verify on the first run: the JSON matches FModel's, `.ueanim` files land next to the `AN_` assets, the `.glb` name is `SK_*_Default.glb` (ExportSession may add a suffix), and whether ACL natives (`setup --with-natives`) are needed. The old `cue4parse` wrapper is dead: its installer copies `Detex.so` before `mkdir`, and it imports the removed `DetexHelper`. **First real run (2026-11-26) findings:** JSON, meshes and non-ACL animations exported for all characters. Textures all failed on Linux because SkiaSharp's native lib was missing; fixed by referencing `SkiaSharp.NativeAssets.Linux.NoDependencies` 2.88.9 in the exporter csproj. About half of the animations failed with `Unsupported compressed data type` (ACL codec), so `setup` now builds CUE4Parse-Natives by default (`--no-natives` to skip) and warns if `CUE4Parse-Natives.so/.dll` is missing. The texture step now covers all textures in the character folders plus `Shared/` and `DefaultMasks/`, honoring the default-skin-only filter (`--all-skins`). Both fixes need a rebuild via `setup`. **Second run:** textures now export for every character. ACL animations still failed even with the natives built: their `BoneCompressionSettings` is `/ACLPlugin/ACLAnimBoneCompressionSettings`, and the exporter never called `provider.LoadVirtualPaths()`, so `/ACLPlugin/` didn't resolve and CUE4Parse left `CompressedDataStructure` null. Program.cs now calls it after `PostMount` and adds a fallback that maps `.../Plugins/.../<Name>/Content/` to `/<Name>/`. Verified on the current Steam pak (build 26791686) with a /tmp build: Absa anims 185/185 (was 97/185), all 37 attack anims present and parsed by `read_ueanim`, poses sane (about 150 cm tall, bones moving). The installed `tools/pak_exporter/bin` still needs `setup` to pick it up. Characters affected: Absa, Galvan, Gouie, LaReina, Slade. **Pak location (2026-11-26):** the exporter and `run_pipeline.py` find the game through Steam, or through `--game-dir`/`RIVALS2_GAME_DIR`/`--pak`; `find-game` shows the choice and the Steam buildid, which the pipeline report records.
- `rivals2_boxes.py`, `decode_attack.py`: legacy and exploratory. `rivals2_boxes.py` imports `Pkg` from `decode_attack.py`, hard-codes the Loxodont path, and `render` needs a box JSON you supply. The `decode_attack.py` docstring calls itself `attack_info.py`. Neither is part of the current workflow.
- `.gitignore` ignores `*.json`, `Rivals2/`, `Engine/`, `Rivals2*.pak`, and `Rivals2*.zip`. No game data or generated frames are tracked. The `.usmap` (3 MB) **is** tracked.
- Large untracked local files: `Rivals2-Windows.pak` (2.7 GB), `Rivals2.zip` (2.7 GB, apparently a copy), `Rivals2/Loxodont.zip` and `Rivals2/Loxodont/` (raw Lox packages), `Engine/Content`, `Rivals2/Exports/` (empty), and `lox.json`.

## 5. Actual state of the data on disk (verified 2026-11-26)

### Exported characters

These 18 have attacks and a skeleton: Absa, Clairen, Etalus, Fleet, Forsburn, Galvan, Gouie, Kohler, Kragg, LaReina, Loxodont, Maypul, Olympia, Orcane, Ranno, Slade, Wrastor, Zetterburn.

- 30–61 ATT JSONs each. Gouie has 61 and 80 variants, apparently because it includes copied moves.
- ~180–380 `.ueanim` each, except **Kohler, which has 0**.
- Only **Loxodont** has GLBs: `SK_Lox_Default.glb` plus `SK_Lox_DefaultMolten.glb`. Its seven material primitives include the axe, tusks, clothing, eyes, and mouth, so the geometry is complete.
- The default GLB has 180 joints against 182 skeleton bones. `MainSystem` and `MotionSystem` are reference-only.

Folders that are skipped by design: `AbyssCreatures`, `DefaultMasks`, `Hurtbox`, `Random`, `Sequence`, `Shared`, `Workshop`, and `Orby`. Orby has a skeleton and 6 animations but no attacks.

### Data quirks found

- **Kohler is a stub in this export.** Its ATT JSONs have no `Properties`: no windows, no animation refs, no hitboxes. It also has no `HB_*.json` and no `.ueanim`. Output is 31 `_Default` folders with 1 reference-pose PNG each, which is useless for the wiki. Kohler may be unreleased or packaged differently. Don't treat it as a renderer bug without checking the export first.
- **Gouie** references `AN_Kra_FAir.ueanim`, a Kragg animation, so lookup inside Gouie's own folder misses it. Two Gouie variants fall back to the reference pose. A fix would search other characters' folders when the object path points there (`/Game/Characters/Kragg/...`).

### `Rivals2/HitboxFrames/` (~5 GB) is stale and inconsistent

- It was generated **11-23 by the committed box-only code**. 16 characters still use legacy `frame_####.png` names, and their `boxes.json` uses the old camera format (`center_y`, no `right`/`rotation_clockwise`).
- **Loxodont** (11-23 14:23) uses descriptive `RoA2_*_HB_####.png` names, box-only.
- **Wrastor is mixed.** Four Fspecial/Fstrong folders were re-rendered 11-25 with descriptive names, and the rest are legacy. The 11-25 run was a partial re-render (`--move` or interrupted).
- **Zetterburn is incomplete**: 30 of 34 move folders, and no `required_` or `missing_animation_ueanim.txt`. The 11-23 `--all` run apparently stopped there.
- **Fix**: rerun `.venv/bin/python rivals2_move_boxes.py --all` with the current code. Box-only mode is fast. The script deletes stale `frame_*.png` and `RoA2_*` frames per move folder, so GIFs will see one naming pattern. Do **not** do `--all --skin-textures` until rendering is faster.
- No `Rivals2/GIFs/` exists yet.

### Python environment

`.venv` runs Python 3.14.10 with Pillow 13.0.0 and NumPy 2.5.5. The obsolete `cue4parse` package, plus pythonnet, is still installed but unused.

`zstandard` is **not** installed, so `.ueanim` decompression currently falls back to system `libzstd` through ctypes. That works on this host, but `requirements.txt` doesn't list zstandard. Add it if portability matters.

Importing `cue4parse` prints "Downloading native libraries." It fetches binaries on import, so don't import it casually.

## 6. Git state

- Branch: `main`, last commit `b55755b`.
- Uncommitted: `rivals2_move_boxes.py` (all the mesh/skin work), `README.md` (mesh docs), and `requirements.txt` (+numpy).
- Untracked: `AGENTS.md`, `progress.md`, and this file.
- The user commits themselves. Commit only when asked.

## 7. Known weaknesses I noticed in the code (not yet fixed)

- `hurt_shapes()` re-reads and re-parses `HB_*.json` **every frame**. It's an easy cache win.
- `find_animation()` runs `rglob` over the character tree for every variant. It's slow and can't cross character folders (the Gouie case).
- ~~`draw_textured_mesh()` loops over triangles in Python~~: vectorized on 2026-11-26 (textured 0.25 → 7 frames/s; `composite_box` cropping took box-only from 3.9 to 44 frames/s). The untextured `--show-character` painter path still loops with Pillow.
- Mesh mode only loads `Skins/Default/SK_*_Default.glb`. The palette prefers `Neutral`, and no CLI flag selects another skin or palette.
- The CM-slot → `CustomColor*` mapping was derived from Loxodont only. Verify it on a second character once another GLB is exported.
- The sweet/sour split is inferred from substrings in the hitbox and damage-property names. It is not an explicit game field.
- The script has no automated tests. Verification so far has been "render a move and look at a frame".
- The user's eventual opacity target is mesh + skeleton + hurtboxes at ~50% with hitboxes fully opaque. It was **deliberately parked** until the skin looks right. Current values: mesh opaque, skeleton and hurtboxes alpha 128, hitboxes 255.

## 8. Open goals (priority as I understand them)

1. **Wiki deliverable first**: regenerate clean box-only frames and GIFs for all characters with the current code, then spot-check a few characters. This is the immediate community value.
2. Fix the cross-character animation lookup (Gouie) and decide what to do about Kohler (re-export, or skip when the ATT has no `Properties`).
3. Mesh and skin fidelity: verify slot mapping across characters, normal-map convention, and toon curve/outline (`CA_Cha_Standard`, `CC_Cha_*`, `MAT_Cha_Standard`). Never promise a match to the `T_*_CSP.png` portrait. It's a 2D select-screen image, not a UV texture.
4. Speed up textured rendering, then find a batch GLB export path in FModel. Currently it's one right-click export per model.
5. Revisit the layer opacity target; add a Windows script for GIF batching.
6. Have the user run `export_characters_from_pak.py setup` then `export --character Loxodont --out /tmp/x`, and diff against the FModel tree before trusting it for all characters.

## 9. Quick resume checklist

```fish
cd ~/projects/rivals2-skeleton
source .venv/bin/activate.fish        # or call .venv/bin/python directly
git status                             # mesh work may still be uncommitted
python rivals2_move_boxes.py --help
python rivals2_move_boxes.py --character Loxodont --move ATT_Lox_Bair --out /tmp/check   # box-only sanity
python rivals2_move_boxes.py --character Loxodont --move ATT_Lox_Bair --skin-texture --out /tmp/check_skin  # ~2 min
git diff --check                       # required before finishing (AGENTS.md)
```

Write verification renders outside the repo (`/tmp` or the session scratchpad). Never commit generated frames or game data.
