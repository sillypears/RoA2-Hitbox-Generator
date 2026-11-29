// Batch-export Rivals 2 character data and optionally decompile stage Blueprints,
// straight from the game's .pak, preserving FModel's folder layout:
//
//   json      every package under the prefix -> <out>/<package path>.json
//             (same serializer FModel uses for "Save Properties")
//   anims     every AN_* sequence (character and article animations) -> .ueanim (UEFormat)
//   meshes    Skins/Default/SK_*_Default      -> .glb (glTF 2.0) plus their
//             materials and textures
//   textures  T_*/CA_*/Textures assets in each character folder plus
//             Characters/Shared and Characters/DefaultMasks -> .png (.hdr)
//   code      Blueprints under Maps/GameplayLevels -> pseudo-C++ .cpp (--include-stages)
//
// Normally run through `python export_characters_from_pak.py`, which builds
// this tool and post-checks the results. Run with --help for options.

using System.Collections.Concurrent;
using System.Text.RegularExpressions;
using CUE4Parse.Compression;
using CUE4Parse.Encryption.Aes;
using CUE4Parse.FileProvider;
using CUE4Parse.FileProvider.Objects;
using CUE4Parse.MappingsProvider.Usmap;
using CUE4Parse.UE4.Assets.Exports;
using CUE4Parse.UE4.Assets.Exports.Animation;
using CUE4Parse.UE4.Assets.Exports.SkeletalMesh;
using CUE4Parse.UE4.Assets.Exports.Texture;
using CUE4Parse.UE4.Objects.UObject;
using CUE4Parse.UE4.Objects.UObject.Editor;
using CUE4Parse.UE4.Objects.Core.Misc;
using CUE4Parse.UE4.Versions;
using CUE4Parse_Conversion;
using CUE4Parse_Conversion.Options;
using Newtonsoft.Json;
using Serilog;

namespace Rivals2PakExporter;

internal sealed class Options
{
    public string Pak = "";
    public string? Usmap;
    public string Game = "GAME_UE5_8";
    public string Out = ".";
    public string Prefix = "Rivals2/Content/Characters/";
    public List<string> Characters = [];
    public bool IncludeStages;
    public HashSet<string> Steps = ["json", "anims", "meshes", "textures", "code"];
    public List<string> AesKeys = [];
    public bool Overwrite;
    public bool AllSkins;
    public bool ListOnly;
    public bool Verbose;
    public bool Progress;
    public int Threads = Environment.ProcessorCount;
}

// Synchronous IProgress (Progress<T> posts callbacks to the thread pool,
// which can reorder them and print after the step's summary line).
internal sealed class InlineProgress<T>(Action<T> report) : IProgress<T>
{
    public void Report(T value) => report(value);
}

public static class Program
{
    // --progress: machine-readable "PROGRESS <step> <phase> <done> <total>"
    // lines on stderr for run_pipeline.py's progress bars, at most 4 a second
    // (the last one of each phase is always printed).
    private static bool _progress;
    private static long _lastProgress;

    private static void ReportProgress(string step, string phase, int done, int total, bool force = false)
    {
        if (!_progress) return;
        var now = Environment.TickCount64;
        var last = Interlocked.Read(ref _lastProgress);
        if (!force && (now - last < 250 || Interlocked.CompareExchange(ref _lastProgress, now, last) != last))
            return;
        if (force) Interlocked.Exchange(ref _lastProgress, now);
        Console.Error.WriteLine($"PROGRESS {step} {phase} {done} {total}");
    }

    private static readonly string[] AllSteps = ["json", "anims", "meshes", "textures", "code"];
    private const string GameplayLevelsPrefix = "Rivals2/Content/Maps/GameplayLevels/";
    // Default-skin skeletal meshes: the character (Skins/Default/SK_*_Default)
    // and article meshes beside it, e.g. Galvan's claw chain
    // (Skins/Default/ChainHand/SK_Gal_DefaultChainHand). Skeleton assets
    // (SK_*_Skeleton) match too but aren't USkeletalMesh, so they're skipped.
    private static readonly Regex DefaultMesh =
        new(@"/Skins/Default/(?:[^/]+/)*SK_[^/]+\.uasset$", RegexOptions.IgnoreCase | RegexOptions.Compiled);
    // Any package inside Skins/<Name>/ where <Name> is not Default.
    private static readonly Regex NonDefaultSkin =
        new(@"/Skins/(?!Default/)[^/]+/", RegexOptions.IgnoreCase | RegexOptions.Compiled);
    // Character-independent folders that material instances pull textures from.
    private static readonly string[] SharedTextureFolders = ["Shared", "DefaultMasks"];

    /// <summary>Texture assets: T_*/t_ui_* textures, CA_* curve atlases
    /// (exported as .hdr), and anything inside a Textures folder.</summary>
    private static bool LooksLikeTexture(GameFile file) =>
        file.Name.StartsWith("T_", StringComparison.OrdinalIgnoreCase)
        || file.Name.StartsWith("CA_", StringComparison.OrdinalIgnoreCase)
        || file.Path.Contains("/Textures/", StringComparison.OrdinalIgnoreCase);

    public static async Task<int> Main(string[] args)
    {
        Options options;
        try
        {
            options = ParseArgs(args);
        }
        catch (ArgumentException ex)
        {
            Console.Error.WriteLine($"error: {ex.Message}\n");
            PrintHelp();
            return 2;
        }
        if (options.Pak == "")
        {
            PrintHelp();
            return 2;
        }

        Log.Logger = new LoggerConfiguration()
            .MinimumLevel.Is(options.Verbose ? Serilog.Events.LogEventLevel.Information
                                             : Serilog.Events.LogEventLevel.Warning)
            .WriteTo.Console()
            .CreateLogger();

        var pak = new FileInfo(options.Pak);
        if (!pak.Exists)
        {
            Console.Error.WriteLine($"Pak not found: {pak.FullName}");
            return 1;
        }
        if (!Enum.TryParse<EGame>(options.Game, ignoreCase: true, out var game))
        {
            Console.Error.WriteLine($"Unknown --game {options.Game}; expected an EGame name such as GAME_UE5_8");
            return 1;
        }

        // Native decompression helpers are downloaded once next to the tool.
        var natives = Path.Combine(AppContext.BaseDirectory, "natives");
        Directory.CreateDirectory(natives);
        await ZlibHelper.InitializeAsync(Path.Combine(natives, ZlibHelper.DllName));
        await OodleHelper.InitializeAsync(Path.Combine(natives, OodleHelper.OodleFileName));

        // Only the archives sitting directly beside the pak are mounted.
        var provider = new DefaultFileProvider(pak.DirectoryName!, SearchOption.TopDirectoryOnly,
                                               new VersionContainer(game), StringComparer.OrdinalIgnoreCase);
        if (!string.IsNullOrEmpty(options.Usmap))
        {
            if (!File.Exists(options.Usmap))
            {
                Console.Error.WriteLine($"Mappings not found: {options.Usmap}");
                return 1;
            }
            provider.MappingsContainer = new FileUsmapTypeMappingsProvider(options.Usmap);
        }
        provider.Initialize();
        provider.Mount();  // unencrypted archives
        foreach (var key in options.AesKeys)
            await provider.SubmitKeyAsync(new FGuid(), new FAesKey(key));
        provider.PostMount();
        // Map plugin mount points such as /ACLPlugin/ to their pak folders,
        // like FModel does after mounting. Without this, every animation whose
        // BoneCompressionSettings is /ACLPlugin/ACLAnimBoneCompressionSettings
        // fails with "Unsupported compressed data type" (most attack anims of
        // Absa, Galvan, Gouie, La Reina, Slade).
        provider.LoadVirtualPaths();
        // Fallback for plugins whose .uplugin/.upluginmanifest isn't packed:
        // <...>/Plugins/<...>/<Name>/Content/... mounts as /<Name>/.
        foreach (var file in provider.Files.Values)
        {
            var path = file.Path;
            var content = path.IndexOf("/Content/", StringComparison.OrdinalIgnoreCase);
            var plugins = path.IndexOf("/Plugins/", StringComparison.OrdinalIgnoreCase);
            if (content < 0 || plugins < 0 || plugins > content) continue;
            var pluginDir = path[..content];
            provider.VirtualPaths.TryAdd(pluginDir[(pluginDir.LastIndexOf('/') + 1)..], pluginDir);
        }
        Console.Error.WriteLine($"Mounted {provider.Files.Count} files, {provider.VirtualPaths.Count} plugin mount points.");
        if (options.Verbose)
            foreach (var (name, dir) in provider.VirtualPaths.OrderBy(kv => kv.Key))
                Console.Error.WriteLine($"  /{name}/ -> {dir}");

        var prefixes = options.Characters.Count == 0
            ? new List<string> { options.Prefix }
            : options.Characters.Select(c => $"{options.Prefix.TrimEnd('/')}/{c}/").ToList();
        // Only the default skin is rendered, so other skins' folders are
        // skipped for every step unless --all-skins is given.
        var packages = provider.Files.Values
            .Where(f => f.IsUePackage && prefixes.Any(p => f.Path.StartsWith(p, StringComparison.OrdinalIgnoreCase)))
            .Where(f => options.AllSkins || !NonDefaultSkin.IsMatch(f.Path))
            .OrderBy(f => f.Path, StringComparer.OrdinalIgnoreCase)
            .ToList();
        if (packages.Count == 0)
        {
            Console.Error.WriteLine($"No packages under {string.Join(", ", prefixes)}. " +
                                    "Check --prefix/--character and that the pak mounted (AES key, game version).");
            return 1;
        }
        Console.Error.WriteLine($"{packages.Count} packages under {string.Join(", ", prefixes)}");

        // Materials also reference textures in shared folders (DefaultMasks,
        // Shared/Eyes, the Shared/Materials/Curves atlas), so the texture step
        // always includes those even when --character narrows the rest.
        var sharedTexturePrefixes = SharedTextureFolders
            .Select(folder => $"{options.Prefix.TrimEnd('/')}/{folder}/").ToList();
        var textureCandidates = provider.Files.Values
            .Where(f => f.IsUePackage
                        && (prefixes.Any(p => f.Path.StartsWith(p, StringComparison.OrdinalIgnoreCase))
                            || sharedTexturePrefixes.Any(p => f.Path.StartsWith(p, StringComparison.OrdinalIgnoreCase)))
                        && (options.AllSkins || !NonDefaultSkin.IsMatch(f.Path))
                        && LooksLikeTexture(f))
            .OrderBy(f => f.Path, StringComparer.OrdinalIgnoreCase)
            .ToList();

        var selections = new Dictionary<string, List<GameFile>>
        {
            ["json"] = packages,
            // Every AN_ sequence, not only Animation/ folders: articles keep
            // theirs beside their skin, e.g. Galvan's claw in
            // Skins/Default/ChainHand/AN_Gal_ChainHand_DSpecial_L. Other skins
            // are already filtered out of `packages`.
            ["anims"] = packages.Where(f => f.Name.StartsWith("AN_", StringComparison.OrdinalIgnoreCase)).ToList(),
            ["meshes"] = packages.Where(f => DefaultMesh.IsMatch(f.Path)).ToList(),
            // Name-based preselection keeps re-runs fast; ExportObjects<UTexture>
            // then exports only packages that really contain a texture.
            ["textures"] = textureCandidates,
            ["code"] = options.IncludeStages
                ? provider.Files.Values.Where(f => f.IsUePackage
                    && f.Path.StartsWith(GameplayLevelsPrefix, StringComparison.OrdinalIgnoreCase))
                    .OrderBy(f => f.Path, StringComparer.OrdinalIgnoreCase).ToList()
                : [],
        };

        if (options.ListOnly)
        {
            foreach (var step in AllSteps.Where(options.Steps.Contains))
            {
                Console.WriteLine($"[{step}] {selections[step].Count} packages");
                foreach (var file in selections[step]) Console.WriteLine($"  {file.Path}");
            }
            return 0;
        }

        _progress = options.Progress;
        var outDir = Path.GetFullPath(options.Out);
        Directory.CreateDirectory(outDir);
        var failures = new ConcurrentBag<string>();
        var exitCode = 0;

        if (options.Steps.Contains("json"))
            ExportJson(provider, selections["json"], outDir, options, failures);
        if (options.Steps.Contains("code"))
            ExportBlueprintCode(provider, selections["code"], outDir, options, failures);
        if (options.Steps.Contains("anims"))
            await ExportObjects<UAnimSequenceBase>("anims", provider, selections["anims"], outDir, options,
                new ExportOptions(meshFormat: EMeshFormat.UEFormat), ["ueanim"], failures);
        if (options.Steps.Contains("meshes"))
        {
            var characterMeshes = selections["meshes"].Where(f => DefaultMesh.IsMatch(f.Path)).ToList();
            await ExportObjects<USkeletalMesh>("meshes", provider, characterMeshes, outDir, options,
                new ExportOptions(meshFormat: EMeshFormat.Gltf2, exportMaterials: true), ["glb"], failures);
        }
        if (options.Steps.Contains("textures"))
            await ExportObjects<UTexture>("textures", provider, selections["textures"], outDir, options,
                new ExportOptions(textureFormat: ETextureFormat.Png), ["png", "hdr"], failures);

        if (!failures.IsEmpty)
        {
            exitCode = 3;
            Console.Error.WriteLine($"\n{failures.Count} failures:");
            foreach (var failure in failures.OrderBy(f => f)) Console.Error.WriteLine($"  {failure}");
        }
        return exitCode;
    }

    private static void ExportJson(DefaultFileProvider provider, List<GameFile> files, string outDir,
                                   Options options, ConcurrentBag<string> failures)
    {
        int written = 0, skipped = 0, processed = 0;
        Parallel.ForEach(files, new ParallelOptions { MaxDegreeOfParallelism = options.Threads }, file =>
        {
            ReportProgress("json", "write", Interlocked.Increment(ref processed), files.Count);
            var target = Path.Combine(outDir, file.PathWithoutExtension + ".json");
            if (!options.Overwrite && File.Exists(target))
            {
                Interlocked.Increment(ref skipped);
                return;
            }
            try
            {
                var package = provider.LoadPackage(file);
                var json = JsonConvert.SerializeObject(package.GetExports(), Formatting.Indented);
                Directory.CreateDirectory(Path.GetDirectoryName(target)!);
                File.WriteAllText(target, json);
                Interlocked.Increment(ref written);
            }
            catch (Exception ex)
            {
                failures.Add($"[json] {file.Path}: {ex.Message}");
            }
        });
        ReportProgress("json", "write", files.Count, files.Count, force: true);
        Console.Error.WriteLine($"[json] wrote {written}, skipped {skipped} existing, of {files.Count}");
    }

    private static void ExportBlueprintCode(DefaultFileProvider provider, List<GameFile> files, string outDir,
                                            Options options, ConcurrentBag<string> failures)
    {
        int written = 0, skipped = 0, processed = 0;
        Parallel.ForEach(files, new ParallelOptions { MaxDegreeOfParallelism = options.Threads }, file =>
        {
            ReportProgress("code", "decompile", Interlocked.Increment(ref processed), files.Count);
            var target = Path.Combine(outDir, file.PathWithoutExtension + ".cpp");
            if (!options.Overwrite && File.Exists(target))
            {
                Interlocked.Increment(ref skipped);
                return;
            }
            try
            {
                var package = provider.LoadPackage(file);
                var exports = package.GetExports().ToList();
                var metadata = exports.OfType<UClassCookedMetaData>().FirstOrDefault();
                var code = exports.OfType<UClass>()
                    .Select(blueprint => blueprint.DecompileBlueprintToPseudo(metadata))
                    .Where(text => !string.IsNullOrWhiteSpace(text))
                    .ToList();
                if (code.Count == 0) return;
                var combined = string.Join("\n\n", code);
                combined = Regex.Replace(combined, @"CallFunc_([A-Za-z0-9_]+)_ReturnValue", "$1");
                combined = Regex.Replace(combined, @"K2Node_DynamicCast_([A-Za-z0-9_]+)", "$1");
                combined = Regex.Replace(combined, @"K2Node_([A-Za-z0-9_]+)", "$1");
                Directory.CreateDirectory(Path.GetDirectoryName(target)!);
                File.WriteAllText(target, combined);
                Interlocked.Increment(ref written);
            }
            catch (Exception ex)
            {
                failures.Add($"[code] {file.Path}: {ex.Message}");
            }
        });
        ReportProgress("code", "decompile", files.Count, files.Count, force: true);
        Console.Error.WriteLine($"[code] wrote {written}, skipped {skipped} existing, of {files.Count} packages");
    }

    private static async Task ExportObjects<T>(string step, DefaultFileProvider provider, List<GameFile> files,
                                               string outDir, Options options, ExportOptions exportOptions,
                                               string[] extensions, ConcurrentBag<string> failures)
        where T : UObject
    {
        var session = new ExportSession { MaxDegreeOfParallelism = options.Threads };
        int queued = 0, skipped = 0, loaded = 0;
        foreach (var file in files)
        {
            ReportProgress(step, "load", ++loaded, files.Count);
            var existing = extensions.Select(ext => Path.Combine(outDir, $"{file.PathWithoutExtension}.{ext}"));
            if (!options.Overwrite && existing.Any(File.Exists))
            {
                skipped++;
                continue;
            }
            try
            {
                var package = provider.LoadPackage(file);
                foreach (var export in package.GetExports().OfType<T>())
                {
                    session.Add(export);
                    queued++;
                }
            }
            catch (Exception ex)
            {
                failures.Add($"[{step}] {file.Path}: {ex.Message}");
            }
        }
        if (queued == 0)
        {
            Console.Error.WriteLine($"[{step}] nothing to export ({skipped} already present)");
            return;
        }
        ReportProgress(step, "load", files.Count, files.Count, force: true);
        var results = await session.RunAsync(outDir, exportOptions,
            new InlineProgress<ExportProgress>(p => ReportProgress(step, "export", p.Completed, p.Total)));
        ReportProgress(step, "export", results.Count, results.Count, force: true);
        var ok = 0;
        foreach (var result in results)
        {
            if (result.Success) ok++;
            else failures.Add($"[{step}] {result.ObjectPath}: {result.Error?.Message}");
        }
        Console.Error.WriteLine($"[{step}] exported {ok} of {results.Count} objects " +
                                $"(incl. dependencies), skipped {skipped} already present");
    }

    private static Options ParseArgs(string[] args)
    {
        var o = new Options();
        for (var i = 0; i < args.Length; i++)
        {
            string Next() => i + 1 < args.Length ? args[++i] : throw new ArgumentException($"{args[i]} needs a value");
            switch (args[i])
            {
                case "--pak": o.Pak = Next(); break;
                case "--usmap": o.Usmap = Next(); break;
                case "--game": o.Game = Next(); break;
                case "--out": o.Out = Next(); break;
                case "--prefix": o.Prefix = Next(); break;
                case "--character": o.Characters.Add(Next()); break;
                case "--include-stages": o.IncludeStages = true; break;
                case "--aes": o.AesKeys.Add(Next()); break;
                case "--threads": o.Threads = Math.Max(1, int.Parse(Next())); break;
                case "--steps":
                    o.Steps = Next().Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
                                    .Select(s => s.ToLowerInvariant()).ToHashSet();
                    var unknown = o.Steps.Except(AllSteps).ToList();
                    if (unknown.Count > 0) throw new ArgumentException($"unknown step(s): {string.Join(", ", unknown)}");
                    break;
                case "--overwrite": o.Overwrite = true; break;
                case "--all-skins": o.AllSkins = true; break;
                case "--list": o.ListOnly = true; break;
                case "--verbose": o.Verbose = true; break;
                case "--progress": o.Progress = true; break;
                case "-h" or "--help": o.Pak = ""; return o;
                default: throw new ArgumentException($"unknown argument {args[i]}");
            }
        }
        return o;
    }

    private static void PrintHelp() => Console.Error.WriteLine("""
        Rivals2PakExporter --pak FILE [options]

          --pak FILE         game archive (every archive in its folder is mounted)
          --usmap FILE       mappings file for unversioned properties
          --game NAME        CUE4Parse EGame value (default GAME_UE5_8)
          --out DIR          output root; files go to DIR/<package path> (default .)
          --prefix PATH      package path prefix (default Rivals2/Content/Characters/)
          --character NAME   only this character folder (repeatable)
          --include-stages   decompile Blueprints under Rivals2/Content/Maps/GameplayLevels/ to .cpp
          --steps LIST       comma list of json,anims,meshes,textures,code (default all)
          --aes HEX          AES key if the archive is encrypted (repeatable)
          --overwrite        replace existing output files (default: skip them)
          --all-skins        also export non-default skins (default: Skins/Default only)
          --list             print what each step would export, then exit
          --threads N        parallelism (default: CPU count)
          --verbose          log every file
          --progress         print PROGRESS <step> <phase> <done> <total> lines (for run_pipeline.py)
        """);
}
