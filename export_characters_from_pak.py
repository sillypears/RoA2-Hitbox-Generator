#!/usr/bin/env python3
"""Batch-export Rivals 2 character and optional stage data from the game's .pak.

Three commands:

  setup    One-time: fetch CUE4Parse (the library FModel is built on) at a
           pinned commit and build tools/pak_exporter. Needs git and the
           .NET 10 SDK (`dotnet`). Re-run after changing --ref.
  export   Export everything rivals2_move_boxes.py reads, preserving the
           Rivals2/Content/Characters/... layout:
             json      properties of every package (ATT_, HB_, CD_, skeletons,
                       materials, palettes, ...) like FModel "Save Properties"
             anims     every AN_* (character + article) -> .ueanim (UEFormat)
             meshes    Skins/Default/**/SK_* (character + article meshes) -> .glb (+ materials/textures)
             textures  every texture in the character folders plus
                       Shared/ and DefaultMasks/ -> .png (curve atlases .hdr)
             glbs      Attacks/ATT_<Char>_<Move>.glb beside each attack JSON,
                       built from the exported files by rivals2_move_boxes.py:
                       the default skin animated per variant (Grounded/
                       Aerial, 60 fps) with every hitbox and hurtbox. Rebuilt
                       only when its inputs changed (--overwrite: always).
           --include-stages decompiles Blueprints beneath
           Rivals2/Content/Maps/GameplayLevels/ to pseudo-C++ .cpp files.
           Only the default skin is exported: packages under any other
           Skins/<Name>/ folder are skipped (--all-skins to include them).
           Existing files are skipped unless --overwrite, so FModel exports
           already on disk are kept.
  check    Report, per character, which renderer inputs are present or
           missing. Works on any export tree (FModel or this tool).
  find-game
           Print which game install / pak the export would read.
  usmap    Generate a .usmap mappings file from the installed game's
           executable with UsmapGen (no game launch, no injection), named
           Rivals2-build<Steam build>.usmap. export uses the newest .usmap in
           the project root, so after a game update: usmap, then export.

The pak is read straight from the game install, so after a Steam update you
just run export again. It is found, in order, from:
  --pak FILE             one specific .pak (every archive beside it is mounted)
  --game-dir DIR         the install folder (or its Content/Paks folder);
                         use this for installs outside Steam's libraries
  RIVALS2_GAME_DIR       environment variable, same meaning as --game-dir
  Steam                  Rivals 2 (app 2217000) in any Steam library, found
                         through libraryfolders.vdf: Windows registry/Program
                         Files, Linux ~/.local/share/Steam, ~/.steam/steam,
                         Flatpak and Snap Steam
  ./Rivals2-Windows.pak  a copy in the project root

Examples:
  python export_characters_from_pak.py setup
  python export_characters_from_pak.py find-game
  python export_characters_from_pak.py export --list            # dry run
  python export_characters_from_pak.py export --game-dir "/mnt/games/SteamLibrary/steamapps/common/Rivals 2"
  python export_characters_from_pak.py export
  python export_characters_from_pak.py export --character Loxodont --steps json,anims
  python export_characters_from_pak.py check
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_PAK = ROOT / "Rivals2-Windows.pak"  # last-resort copy in the project root
PAK_NAME = "Rivals2-Windows.pak"
STEAM_APP_ID = "2217000"  # Rivals of Aether II
STEAM_INSTALL_DIR = "Rivals 2"  # steamapps/common/<this>, if the app manifest is unreadable
GAME_DIR_ENV = "RIVALS2_GAME_DIR"
DEFAULT_MAP = ROOT / "Rivals2-5.8.0-0+UE5-5418fa4e.usmap"  # Kertic's mapping, from before generation existed
CHARACTERS = ROOT / "Rivals2/Content/Characters"
TOOL_DIR = ROOT / "tools/pak_exporter"
TOOL_PROJECT = TOOL_DIR / "Rivals2PakExporter.csproj"
TOOL_BIN = TOOL_DIR / "bin"
TOOL_DLL = TOOL_BIN / "Rivals2PakExporter.dll"
VENDOR = ROOT / "tools/vendor/CUE4Parse"
# UsmapGen (Ka1serM) writes a .usmap from the game's executable without
# running the game. Its source comes with CUE4Parse-Natives; setup builds it.
USMAPGEN_SOURCE = VENDOR / "CUE4Parse-Natives/UsmapGen/external/UsmapGen"
USMAPGEN_DIR = ROOT / "tools/usmapgen"
USMAPGEN_BIN = USMAPGEN_DIR / ("usmapgen.exe" if os.name == "nt" else "usmapgen")
USMAPGEN_RELEASES = "https://github.com/Ka1serM/UsmapGen/releases"
CUE4PARSE_URL = "https://github.com/FabianFG/CUE4Parse.git"
# Commit the exporter was written against (2026-11-23). Newer commits may
# change CUE4Parse's API; pass --ref to try one.
CUE4PARSE_REF = "5bc69da12e83de97d811962a69f90ce3c5904737"
STEPS = ("json", "anims", "meshes", "textures", "code", "glbs")
# Steps done by rivals2_move_boxes.py from the exported files, not by the
# C# exporter: glbs writes Attacks/ATT_<Char>_<Move>.glb per attack.
PYTHON_STEPS = ("glbs",)


def run(command, **kwargs):
    print("+", " ".join(str(part) for part in command), file=sys.stderr)
    return subprocess.run([str(part) for part in command], check=True, **kwargs)


def require(tool, hint):
    if not shutil.which(tool):
        raise SystemExit(f"{tool!r} is not on PATH. {hint}")


# ---------------------------------------------------------------- find game
def steam_roots():
    """Folders where a Steam client may keep steamapps/libraryfolders.vdf."""
    roots = []
    if sys.platform == "win32":
        try:
            import winreg
            for hive, key, value in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                                     (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                                     (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath")):
                try:
                    with winreg.OpenKey(hive, key) as handle:
                        roots.append(Path(winreg.QueryValueEx(handle, value)[0]))
                except OSError:
                    pass
        except ImportError:
            pass
        for env in ("ProgramFiles(x86)", "ProgramFiles"):
            if os.environ.get(env):
                roots.append(Path(os.environ[env]) / "Steam")
    else:
        home = Path.home()
        roots += [home / ".local/share/Steam", home / ".steam/steam", home / ".steam/root",
                  home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",  # Flatpak
                  home / "snap/steam/common/.local/share/Steam",                  # Snap
                  home / "Library/Application Support/Steam"]                      # macOS
    unique, seen = [], set()
    for root in roots:
        try:
            key = root.resolve()
        except OSError:
            continue
        if key not in seen and (root / "steamapps").is_dir():
            seen.add(key)
            unique.append(root)
    return unique


def vdf_values(path, key):
    """All "key" "value" pairs for one key in a Steam .vdf/.acf text file."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [m.group(1).replace("\\\\", "\\") for m in re.finditer(rf'"{key}"\s+"([^"]*)"', text, re.I)]


def steam_game_dirs():
    """(install folder, buildid or None) for Rivals 2 in every Steam library."""
    found, seen = [], set()
    for root in steam_roots():
        libraries = [root] + [Path(p) for p in vdf_values(root / "steamapps/libraryfolders.vdf", "path")]
        for library in libraries:
            manifest = library / "steamapps" / f"appmanifest_{STEAM_APP_ID}.acf"
            names = vdf_values(manifest, "installdir") or [STEAM_INSTALL_DIR]
            build = (vdf_values(manifest, "buildid") or [None])[0]
            game = library / "steamapps/common" / names[0]
            try:
                key = game.resolve()
            except OSError:
                continue
            if key not in seen and game.is_dir():
                seen.add(key)
                found.append((game, build))
    return found


def pak_in(folder):
    """The game pak inside an install folder, its Paks folder, or None."""
    folder = Path(folder)
    for paks in (folder, folder / "Content/Paks", folder / "Rivals2/Content/Paks"):
        if (paks / PAK_NAME).is_file():
            return paks / PAK_NAME
    for paks in (folder, folder / "Content/Paks", folder / "Rivals2/Content/Paks"):
        candidates = sorted(paks.glob("*.pak")) if paks.is_dir() else []
        if candidates:
            return candidates[0]
    return None


def steam_build_for(pak):
    """Steam buildid of the install a pak sits in, however it was found."""
    try:
        resolved = Path(pak).resolve()
    except OSError:
        return None
    for game, build in steam_game_dirs():
        try:
            if resolved.is_relative_to(game.resolve()):
                return build
        except OSError:
            continue
    return None


def locate_pak(pak=None, game_dir=None):
    """Find the pak to read. Returns (pak path, source description, Steam buildid or None)."""
    found, source, build = _locate_pak(pak, game_dir)
    return found, source, build or steam_build_for(found)


def _locate_pak(pak=None, game_dir=None):
    if pak:
        pak = Path(pak).expanduser()
        if not pak.is_file():
            raise SystemExit(f"--pak file not found: {pak}")
        return pak, "--pak", None
    for label, folder in (("--game-dir", game_dir), (GAME_DIR_ENV, os.environ.get(GAME_DIR_ENV))):
        if folder:
            folder = Path(folder).expanduser()
            found = pak_in(folder)
            if not found:
                raise SystemExit(f"No {PAK_NAME} under {label} {folder} (looked in it, Content/Paks "
                                 "and Rivals2/Content/Paks)")
            return found, label, None
    for game, build in steam_game_dirs():
        found = pak_in(game)
        if found:
            return found, "Steam", build
    if DEFAULT_PAK.is_file():
        return DEFAULT_PAK, "project root", None
    raise SystemExit(
        "Could not find Rivals 2. Looked in every Steam library "
        f"({', '.join(str(r) for r in steam_roots()) or 'no Steam install found'}) and for "
        f"{DEFAULT_PAK.name} in the project root.\nPoint at the install with --game-dir DIR "
        f"(or set {GAME_DIR_ENV}), e.g. --game-dir \"/path/to/steamapps/common/Rivals 2\".")


def cmd_find_game(args):
    pak, source, build = locate_pak(args.pak, args.game_dir)
    size = pak.stat().st_size / 1e9
    print(f"pak:     {pak}  ({size:.2f} GB)")
    print(f"found:   {source}")
    if build:
        print(f"buildid: {build}  (Steam build; changes with every game update)")
    others = [p.name for p in sorted(pak.parent.iterdir()) if p.suffix.lower() in (".pak", ".utoc") and p != pak]
    if others:
        print(f"also mounted from that folder: {', '.join(others)}")
    return 0


# --------------------------------------------------------------------- usmap
def default_usmap():
    """The newest .usmap in the project root (a generated one wins once it
    exists), else Kertic's original file name."""
    maps = sorted(ROOT.glob("*.usmap"), key=lambda p: p.stat().st_mtime)
    return maps[-1] if maps else DEFAULT_MAP


def usmap_name(build):
    return f"Rivals2-build{build}.usmap" if build else "Rivals2-generated.usmap"


def game_executable(pak):
    """Rivals2-Win64-Shipping.exe for a pak in <install>/Rivals2/Content/Paks."""
    for folder in (pak.parent, *pak.parents):
        candidates = sorted((folder / "Binaries/Win64").glob("*-Shipping.exe")) if folder.is_dir() else []
        if candidates:
            return candidates[0]
    return None


def build_usmapgen():
    """Build the usmapgen command-line tool from the vendored source (not on
    Windows; see USMAPGEN_RELEASES). Returns True when it's ready."""
    if os.name == "nt":
        print(f"\nusmapgen: building it on Windows needs llvm-mingw; download usmapgen.exe from "
              f"{USMAPGEN_RELEASES} into {USMAPGEN_DIR.relative_to(ROOT)} instead.", file=sys.stderr)
        return USMAPGEN_BIN.is_file()
    if not (USMAPGEN_SOURCE / "CMakeLists.txt").is_file():
        print("\nusmapgen: source not checked out (setup --no-natives skips CUE4Parse's submodules).",
              file=sys.stderr)
        return False
    missing = [tool for tool in ("cmake", "clang", "clang++") if not shutil.which(tool)]
    if missing:
        print(f"\nusmapgen: not built, needs {', '.join(missing)} (UsmapGen builds with Clang and libc++).",
              file=sys.stderr)
        return False
    build = USMAPGEN_DIR / "build"
    generator = ["-G", "Ninja"] if shutil.which("ninja") else []
    # Tests off: UsmapGen's tests download about 2 GB of dedicated servers.
    run(["cmake", "-S", USMAPGEN_SOURCE, "-B", build, *generator, "-DCMAKE_BUILD_TYPE=Release",
         "-DCMAKE_C_COMPILER=clang", "-DCMAKE_CXX_COMPILER=clang++",
         "-DUSMAPGEN_BUILD_TESTS=OFF", "-DUSMAPGEN_BUILD_TOOLS=ON"])
    built = build / "tools/usmapgen"
    if subprocess.run(["cmake", "--build", build, "--target", "usmapgen"]).returncode != 0:
        # Its Linux build links fully static, which needs LLVM's static
        # libunwind; many distros don't ship it. Link normally instead.
        print("usmapgen: static link failed, linking against the system libraries instead", file=sys.stderr)
        libs = [build / "src/libUsmapGen.a", build / "external/zydis/libZydis.a",
                build / "external/zydis/zycore/libZycore.a", *sorted((build / "external").glob("libUsmapGen*.a"))]
        run(["clang++", "-O3", "-flto=thin", "-stdlib=libc++", "-fuse-ld=lld",
             build / "tools/CMakeFiles/usmapgen.dir/Generate/Main.cpp.o", "-o", built, *libs, "-lm"])
    shutil.copy2(built, USMAPGEN_BIN)
    print(f"Built {USMAPGEN_BIN.relative_to(ROOT)}")
    return True


def cmd_usmap(args):
    pak, source, build = locate_pak(args.pak, args.game_dir)
    exe = game_executable(pak)
    if not exe:
        raise SystemExit(f"No Binaries/Win64/*-Shipping.exe found above {pak.parent}")
    tool = Path(args.usmapgen) if args.usmapgen else USMAPGEN_BIN
    if not tool.is_file():
        raise SystemExit(f"{tool} not found. Run: python {Path(__file__).name} setup"
                         + (f"  (or download usmapgen.exe from {USMAPGEN_RELEASES})" if os.name == "nt" else ""))
    out = args.out or ROOT / usmap_name(build)
    if out.is_file() and not args.overwrite:
        print(f"{out.name} already exists for this game build (--overwrite to regenerate).")
        return 0
    command = [tool, exe, out]
    if args.compression:
        command += ["--compression", args.compression]
    run(command)
    in_root = out.resolve().parent == ROOT
    print(f"Wrote {out}" + (f" (Steam build {build})" if build else "")
          + (f". export now uses it by default (newest .usmap in {ROOT.name}/)." if in_root
             else f". Use it with: export --usmap {out}"))
    return 0


# --------------------------------------------------------------------- setup
def cmd_setup(args):
    require("git", "Install git first.")
    require("dotnet", "Install the .NET 10 SDK: https://dotnet.microsoft.com/download")
    sdks = subprocess.run(["dotnet", "--list-sdks"], capture_output=True, text=True).stdout
    if not any(line.split(".")[0].isdigit() and int(line.split(".")[0]) >= 10 for line in sdks.splitlines()):
        raise SystemExit(f"CUE4Parse targets .NET 10; `dotnet --list-sdks` shows:\n{sdks or '  (none)'}")

    # Fetch exactly one commit instead of the full history.
    if not (VENDOR / ".git").is_dir():
        VENDOR.mkdir(parents=True, exist_ok=True)
        run(["git", "init", "--quiet", VENDOR])
        run(["git", "-C", VENDOR, "remote", "add", "origin", CUE4PARSE_URL])
    run(["git", "-C", VENDOR, "fetch", "--depth", "1", "origin", args.ref])
    run(["git", "-C", VENDOR, "checkout", "--quiet", "--force", "FETCH_HEAD"])

    env = dict(os.environ)
    if args.no_natives:
        env["CUE4PARSE_SKIP_NATIVE"] = "1"
    else:
        # CUE4Parse's C++ helpers. Rivals 2 needs them: most of its animations
        # are ACL-compressed, and without the helper they fail with
        # "Unsupported compressed data type". Needs cmake and a C++ compiler.
        require("cmake", "Install cmake and a C++ compiler (gcc/clang, or MSVC on Windows).")
        run(["git", "-C", VENDOR, "submodule", "update", "--init", "--recursive", "--depth", "1"])
    run(["dotnet", "publish", TOOL_PROJECT, "-c", "Release", "-o", TOOL_BIN], env=env)

    # CUE4Parse's build ignores a failed C++ build and carries on, so verify
    # that the helper library really landed next to the exporter.
    natives = sorted(TOOL_BIN.glob("CUE4Parse-Natives.*"))
    if not args.no_natives and not natives:
        print("\nWARNING: CUE4Parse-Natives was not built (check the cmake output above). "
              "ACL-compressed animations will fail to export with 'Unsupported compressed data type'.",
              file=sys.stderr)
    elif natives:
        print(f"\nNative helpers: {', '.join(p.name for p in natives)}")
    print(f"Built {TOOL_DLL.relative_to(ROOT)}. Next: python {Path(__file__).name} export --list")
    if not args.no_natives:
        build_usmapgen()


# -------------------------------------------------------------------- export
def project_python():
    """The project venv's Python (numpy, Pillow), else this interpreter."""
    venv = ROOT / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
    return venv if venv.is_file() else Path(sys.executable)


def export_attack_glbs(args):
    """The glbs step: ATT_<Char>_<Move>.glb beside each attack JSON, built by
    rivals2_move_boxes.py from the exported data (model, animations,
    hitboxes, hurtboxes). Only GLBs whose inputs changed are rebuilt, unless
    --overwrite. Returns 0, or 3 when some failed (like the C# steps)."""
    command = [project_python(), ROOT / "rivals2_move_boxes.py", "--attack-glbs"]
    command += [part for name in args.character for part in ("--character", name)] or ["--all"]
    if args.overwrite:
        command.append("--force")
    if args.out.resolve() != ROOT:
        print("[glbs] skipped: attack GLBs are built in the project's own Rivals2/Content tree "
              "(--out points elsewhere)", file=sys.stderr)
        return 0
    return subprocess.run([str(part) for part in command]).returncode


def cmd_export(args):
    native_steps = [step for step in args.steps if step not in PYTHON_STEPS]
    if not native_steps:  # only Python-side steps: no game files needed
        if args.list:
            print("[glbs] one ATT_<Char>_<Move>.glb per attack asset with a default skin mesh")
            return 0
        code = export_attack_glbs(args)
        if not args.no_check:
            print()
            cmd_check(args)
        return code
    require("dotnet", "Install the .NET 10 SDK and run the setup command first.")
    if not TOOL_DLL.is_file():
        raise SystemExit(f"{TOOL_DLL.relative_to(ROOT)} not found; run: python {Path(__file__).name} setup")
    pak, source, build = locate_pak(args.pak, args.game_dir)
    print(f"Reading {pak} (found via {source}{f', Steam build {build}' if build else ''})", file=sys.stderr)
    args.usmap = args.usmap or default_usmap()
    if not args.usmap.is_file():
        raise SystemExit(f"usmap file not found: {args.usmap}")
    print(f"Mappings: {args.usmap.name}", file=sys.stderr)
    command = ["dotnet", TOOL_DLL, "--pak", pak.resolve(), "--usmap", args.usmap.resolve(),
               "--game", args.game, "--out", args.out.resolve(), "--steps", ",".join(native_steps)]
    for character in args.character:
        command += ["--character", character]
    if args.include_stages:
        command.append("--include-stages")
    for key in args.aes:
        command += ["--aes", key]
    if args.overwrite:
        command.append("--overwrite")
    if args.all_skins:
        command.append("--all-skins")
    if args.list:
        command.append("--list")
    if args.verbose:
        command.append("--verbose")
    if args.progress:
        command.append("--progress")
    result = subprocess.run([str(part) for part in command])
    if args.list:
        return result.returncode
    if result.returncode not in (0, 3):  # 3 = finished with some per-file failures
        raise SystemExit(f"exporter failed with exit code {result.returncode}")
    code = result.returncode
    if "glbs" in args.steps:
        glb_code = export_attack_glbs(args)
        if glb_code not in (0, 3):
            raise SystemExit(f"attack GLB step failed with exit code {glb_code}")
        code = max(code, glb_code)
    if not args.no_check:
        print()
        cmd_check(args)
    return code


# --------------------------------------------------------------------- check
def attack_export(data):
    """The ATT_ export in an exported attack JSON, or None. Other JSON in an
    Attacks folder (e.g. another tool's ATT_*_meta.json, a dict) isn't one."""
    if not isinstance(data, list):
        return None
    return next((e for e in data if isinstance(e, dict) and str(e.get("Type", "")).startswith("ATT_")), None)


def attack_files(folder):
    """ATT_*.json files in an Attacks folder that really hold an attack."""
    found = []
    for path in sorted(Path(folder).glob("ATT_*.json")):
        try:
            if attack_export(json.loads(path.read_text(encoding="utf-8"))) is not None:
                found.append(path)
        except (OSError, ValueError):
            continue
    return found


def attack_animation_names(attack_path):
    """Animation basenames an attack asset references (Grounded/Aerial)."""
    try:
        data = json.loads(attack_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    attack = attack_export(data)
    if attack is None or "Properties" not in attack:
        return None
    names = []
    for key in ("GroundedAnimation", "AerialAnimation"):
        ref = attack["Properties"].get(key)
        if isinstance(ref, dict) and ref.get("ObjectPath"):
            names.append(ref["ObjectPath"].rsplit("/", 1)[-1].split(".", 1)[0])
    return names


def check_character(char_dir):
    attacks = attack_files(char_dir / "Attacks")
    skeletons = sorted((char_dir / "Animation").glob("*Skeleton.json"))
    if not attacks:
        return None  # not a playable character folder (Shared, Orby, ...)
    row = {"attacks": len(attacks), "skeleton": bool(skeletons)}
    cd = char_dir / f"CD_{char_dir.name}.json"
    if not cd.is_file():
        cd = next(iter(sorted(char_dir.glob("CD_*.json"))), None)
    row["character_data"] = bool(cd)
    physics = None
    if cd:
        for entry in json.loads(cd.read_text(encoding="utf-8")):
            ref = entry.get("Properties", {}).get("HurtboxesPhysicsAsset") or {}
            if ref.get("ObjectPath"):
                physics = ROOT / (ref["ObjectPath"].rsplit(".", 1)[0] + ".json")
                break
    row["physics"] = bool(physics and physics.is_file()) or any(char_dir.glob("HB_*.json"))

    have = {p.stem for p in char_dir.rglob("*.ueanim")}
    needed, empty = set(), 0
    for attack in attacks:
        names = attack_animation_names(attack)
        if names is None:
            empty += 1
        else:
            needed.update(names)
    row["empty_attacks"] = empty
    row["anims_needed"] = len(needed)
    row["anims_missing"] = sorted(n for n in needed if n not in have)
    glbs = sorted((char_dir / "Skins/Default").glob("SK_*_Default.glb"))
    row["glb"] = glbs[0].name if glbs else None
    # Textures the default skin's material instances point at (masks,
    # normals, ...). Render targets (RT_*) have no exportable content.
    referenced = set()
    for material in (char_dir / "Skins/Default").glob("MI_*.json"):
        try:
            entries = json.loads(material.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for entry in entries if isinstance(entries, list) else [entries]:
            textures = entry.get("Textures") if isinstance(entry, dict) else None
            for ref in (textures or {}).values():
                path = ref.get("ObjectPath", "") if isinstance(ref, dict) else ""
                if path.startswith("Rivals2/Content/Characters/") and "/RT_" not in path:
                    referenced.add(path.rsplit(".", 1)[0])
    row["textures_needed"] = len(referenced)
    row["textures_missing"] = sorted(p for p in referenced
                                     if not ((ROOT / f"{p}.png").is_file() or (ROOT / f"{p}.hdr").is_file()))
    return row


def cmd_check(args):
    root = (args.out / "Rivals2/Content/Characters") if getattr(args, "out", None) else CHARACTERS
    names = args.character or sorted(p.name for p in root.iterdir() if p.is_dir())
    print(f"Renderer inputs under {root}:")
    print(f"{'character':12s} {'ATT':>4s} {'skel':>4s} {'CD':>3s} {'HB':>3s} {'anims':>9s} "
          f"{'skin tex':>9s}  default mesh")
    problems = 0
    for name in names:
        row = check_character(root / name)
        if row is None:
            continue
        anim = f"{row['anims_needed'] - len(row['anims_missing'])}/{row['anims_needed']}"
        tex = (f"{row['textures_needed'] - len(row['textures_missing'])}/{row['textures_needed']}"
               if row["textures_needed"] else "-")
        flag = lambda ok: "yes" if ok else "NO"
        print(f"{name:12s} {row['attacks']:4d} {flag(row['skeleton']):>4s} {flag(row['character_data']):>3s} "
              f"{flag(row['physics']):>3s} {anim:>9s} {tex:>9s}  {row['glb'] or '-'}")
        notes = []
        if row["empty_attacks"]:
            notes.append(f"{row['empty_attacks']} ATT files have no Properties (stub export; frames will be empty)")
        if row["anims_missing"]:
            shown = ", ".join(row["anims_missing"][:4]) + (" ..." if len(row["anims_missing"]) > 4 else "")
            notes.append(f"missing .ueanim: {shown}")
        if row["textures_missing"] and row["glb"]:
            shown = ", ".join(p.rsplit("/", 1)[-1] for p in row["textures_missing"][:3])
            notes.append(f"{len(row['textures_missing'])} default-skin textures missing "
                         f"(--skin-textures needs them): {shown} ...")
        for note in notes:
            print(f"{'':12s}   - {note}")
        problems += bool(notes) or not (row["skeleton"] and row["physics"])
    print("\nNotes: 'anims' counts animations referenced by ATT files; a reference to another"
          " character's animation (e.g. Gouie -> AN_Kra_FAir) shows as missing. A default mesh is"
          " only needed for --show-character/--skin-textures.")
    return 1 if problems else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    setup = sub.add_parser("setup", help="fetch CUE4Parse and build the exporter (one time)")
    setup.add_argument("--ref", default=CUE4PARSE_REF,
                       help=f"CUE4Parse commit/branch/tag to build against (default: {CUE4PARSE_REF[:10]})")
    setup.add_argument("--no-natives", action="store_true",
                       help="skip CUE4Parse's C++ helpers (no cmake needed, but ACL-compressed "
                            "animations, most of Rivals 2's, will fail to export)")

    export = sub.add_parser("export", help="export character data from the pak")
    def add_game_args(sub_parser):
        sub_parser.add_argument("--game-dir", type=Path,
                                help=f"Rivals 2 install folder, e.g. \".../steamapps/common/Rivals 2\" "
                                     f"(default: ${GAME_DIR_ENV}, else found through Steam)")
        sub_parser.add_argument("--pak", type=Path,
                                help="one specific .pak file instead (overrides --game-dir)")

    add_game_args(export)
    export.add_argument("--usmap", type=Path,
                        help="mappings file (default: the newest .usmap in the project root)")
    export.add_argument("--game", default="GAME_UE5_8", help="CUE4Parse game version (default: GAME_UE5_8)")
    export.add_argument("--out", type=Path, default=ROOT,
                        help="output root; files land in OUT/Rivals2/Content/Characters/... (default: project root)")
    export.add_argument("--character", action="append", default=[],
                        help="only this character folder, e.g. Loxodont (repeatable; default: all)")
    export.add_argument("--include-stages", action="store_true",
                        help="also decompile GameplayLevels Blueprints to pseudo-C++ .cpp files")
    export.add_argument("--steps", type=lambda s: [x.strip() for x in s.split(",") if x.strip()],
                        default=list(STEPS), help="comma list of json,anims,meshes,textures,code (default: all)")
    export.add_argument("--aes", action="append", default=[], help="AES key in hex if the pak is encrypted (repeatable)")
    export.add_argument("--overwrite", action="store_true", help="replace existing files instead of skipping them")
    export.add_argument("--all-skins", action="store_true",
                        help="also export non-default skins (default: only Skins/Default; other skins are skipped)")
    export.add_argument("--list", action="store_true", help="dry run: print what each step would export")
    export.add_argument("--verbose", action="store_true", help="log every exported file")
    export.add_argument("--progress", action="store_true",
                        help="print machine-readable PROGRESS lines (used by run_pipeline.py's progress bars)")
    export.add_argument("--no-check", action="store_true",
                        help="don't run the check report after exporting (run_pipeline.py runs it once itself)")

    check = sub.add_parser("check", help="report missing renderer inputs per character")
    check.add_argument("--character", action="append", default=[], help="only this character (repeatable)")

    find_game = sub.add_parser("find-game", help="show which game install/pak export would read")
    add_game_args(find_game)

    usmap = sub.add_parser("usmap", help="generate a .usmap mappings file from the installed game's executable")
    add_game_args(usmap)
    usmap.add_argument("--out", type=Path, help="output file (default: Rivals2-build<Steam build>.usmap in the project root)")
    usmap.add_argument("--usmapgen", help=f"usmapgen executable (default: {USMAPGEN_BIN.relative_to(ROOT)}, built by setup)")
    usmap.add_argument("--compression", choices=("zstd", "brotli", "oodle", "none"),
                       help="usmap compression (default: usmapgen's, zstd)")
    usmap.add_argument("--overwrite", action="store_true", help="regenerate even if the file exists")

    args = parser.parse_args()
    if args.command == "export":
        bad = [s for s in args.steps if s not in STEPS]
        if bad:
            parser.error(f"unknown --steps value(s): {', '.join(bad)}")
    handler = {"setup": cmd_setup, "export": cmd_export, "check": cmd_check,
               "find-game": cmd_find_game, "usmap": cmd_usmap}[args.command]
    return handler(args) or 0


if __name__ == "__main__":
    raise SystemExit(main())
