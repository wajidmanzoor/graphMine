#!/usr/bin/env python3
"""Build unchanged pinned Mt-KaHyPar with local, pinned dependency repositories."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

PINS = {
    "upstream": ("https://github.com/kahypar/mt-kahypar.git", "efbd81d1d93f2177096d181946fcb2fc0ca3a997", "LICENSE"),
    "dependencies/cli11": ("https://github.com/CLIUtils/CLI11.git", "cbd58a3696887b34c70949aef21a71735a0c2ad5", "LICENSE"),
    "dependencies/tbb": ("https://github.com/uxlfoundation/oneTBB.git", "3046c8b0c29df995980003ea24f4d78c80ec0c8d", "LICENSE.txt"),
    "dependencies/shared": ("https://github.com/kahypar/kahypar-shared-resources.git", "e01b552d49d9235fadb2dc4ca683e714694946c5", "LICENSE"),
    "dependencies/whfc": ("https://github.com/larsgottesbueren/WHFC.git", "d53f175660c54deebc65cdc10ec63a298841fd4c", "LICENSE"),
}
OPTIONS = {"BUILD_SHARED_LIBS": "ON", "KAHYPAR_PYTHON": "OFF", "KAHYPAR_ENABLE_TESTING": "OFF",
           "KAHYPAR_DOWNLOAD_TBB": "ON", "KAHYPAR_DISABLE_HWLOC": "ON", "KAHYPAR_DISABLE_PARLAY": "ON",
           "KAHYPAR_ENABLE_ARCH_COMPILE_OPTIMIZATIONS": "OFF", "CMAKE_INSTALL_LIBDIR": "lib",
           "CMAKE_INSTALL_RPATH": "$ORIGIN", "CMAKE_BUILD_TYPE": "Release"}

def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--cc", required=True)
    parser.add_argument("--cxx", required=True)
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--print-prefix", action="store_true")
    parser.add_argument("--with-cli", action="store_true",
                        help="Also build the original MtKaHyPar command for AxonCUDA initialization")
    args = parser.parse_args()
    options = dict(OPTIONS)
    if args.with_cli:
        options["KAHYPAR_INSTALL_CLI"] = "ON"
    identity = {"pins": PINS, "options": options, "recipe_sha256": sha(__file__),
                "compilers": {str(Path(c).resolve()): subprocess.check_output([c, "--version"], text=True)
                              for c in [args.cc, args.cxx]}}
    # JSON normalizes tuples, so use the same identity when reading the cache.
    identity = json.loads(json.dumps(identity))
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:24]
    directory = args.cache.resolve() / ("mt-kahypar-" + key)
    prefix = directory / "install"
    if args.print_prefix:
        print(prefix); return
    sources = {}
    for relative, (_, pin, _) in PINS.items():
        source = args.source_root.resolve() / relative
        if subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip() != pin:
            raise SystemExit(f"Initialize {relative} at {pin}")
        if subprocess.check_output(["git", "-C", source, "status", "--porcelain", "--untracked-files=all"], text=True):
            raise SystemExit(f"{relative} has modified source bytes")
        files = subprocess.check_output(["git", "-C", source, "ls-files"], text=True).splitlines()
        sources[relative] = {f: sha(source / f) for f in files if (source / f).is_file()}
    manifest = prefix / "graphmine-build.json"
    if manifest.is_file():
        saved = json.loads(manifest.read_text())
        if saved["identity"] != identity or saved["source_files"] != sources:
            raise SystemExit("Mt-KaHyPar cache identity differs")
        for f, digest in saved["installed_files"].items():
            if sha(prefix / f) != digest: raise SystemExit(f"Cached file changed: {f}")
        print(f"Reusing verified Mt-KaHyPar package: {prefix}"); return
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "source"
    shutil.copytree(args.source_root.resolve() / "upstream", source,
                    ignore=shutil.ignore_patterns(".git"), dirs_exist_ok=True)
    build = directory / "build"
    # The unchanged upstream recipe fetches dependencies. Redirect each exact
    # URL to the validated local repository; no network is needed for the build.
    environment = dict(os.environ)
    environment["GIT_CONFIG_COUNT"] = "5"
    environment["GIT_CONFIG_KEY_0"] = "protocol.file.allow"
    environment["GIT_CONFIG_VALUE_0"] = "always"
    for i, (relative, (url, _, _)) in enumerate(list(PINS.items())[1:], 1):
        environment[f"GIT_CONFIG_KEY_{i}"] = f"url.{(args.source_root.resolve() / relative).as_uri()}.insteadOf"
        environment[f"GIT_CONFIG_VALUE_{i}"] = url
    commands = [
        ("configure", ["cmake", "-S", source, "-B", build, "-G", "Ninja",
                       f"-DCMAKE_C_COMPILER={args.cc}", f"-DCMAKE_CXX_COMPILER={args.cxx}",
                       f"-DCMAKE_INSTALL_PREFIX={prefix}", *[f"-D{k}={v}" for k,v in options.items()]]),
        ("build", ["cmake", "--build", build, "--target",
                   "libmtkahypar.so" if args.with_cli else "mtkahypar", "--parallel", str(args.jobs)]),
        ("install", ["cmake", "--install", build, "--component", "MtKaHyPar_Lib"]),
    ]
    if args.with_cli:
        commands.extend([
            ("cli-build", ["cmake", "--build", build, "--target", "MtKaHyPar-CLI", "--parallel", str(args.jobs)]),
            ("cli-install", ["cmake", "--install", build, "--component", "MtKaHyPar_CLI"]),
        ])
    for name, command in commands:
        log = directory / (name + ".log")
        with log.open("w") as output:
            result = subprocess.run(command, env=environment, stdout=output, stderr=subprocess.STDOUT)
        if result.returncode: raise SystemExit(f"Mt-KaHyPar {name} failed: {log}")
    dependency_roots = {"dependencies/cli11": build/"_deps/cli11-src",
                        "dependencies/tbb": build/"_deps/tbb-src",
                        "dependencies/shared": build/"external_tools/kahypar-shared-resources",
                        "dependencies/whfc": build/"external_tools/WHFC"}
    for relative, original in {"upstream": source, **dependency_roots}.items():
        if relative != "upstream":
            pin = subprocess.check_output(["git", "-C", original, "rev-parse", "HEAD"], text=True).strip()
            if pin != PINS[relative][1]: raise SystemExit(f"Fetched dependency pin mismatch: {relative}")
        for f, digest in sources[relative].items():
            if sha(original / f) != digest: raise SystemExit(f"Build changed upstream source: {relative}/{f}")
        notice = prefix / "share/graphmine/licenses/mt-kahypar" / relative
        notice.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original / PINS[relative][2], notice / PINS[relative][2])
    for library in build.rglob("libtbb*.so*"):
        if library.is_file(): shutil.copy2(library.resolve(), prefix / "lib" / library.name)
    if not (prefix / "lib/libtbb.so.12").exists(): raise SystemExit("TBB runtime library was not packaged")
    if args.with_cli:
        # Install colocated with TBB so the CLI can use the same $ORIGIN
        # search path as the verified libraries, without a global PATH entry.
        cli = prefix / "bin/mtkahypar"
        if not cli.is_file(): raise SystemExit("Missing Mt-KaHyPar CLI")
        cli.replace(prefix / "lib/mtkahypar")
    files = {str(p.relative_to(prefix)): sha(p) for p in sorted(prefix.rglob("*")) if p.is_file()}
    manifest.write_text(json.dumps({"identity":identity,"source_files":sources,"installed_files":files,
                                    "upstream_copies_unchanged":True},indent=2)+"\n")
    print(f"Built verified Mt-KaHyPar package: {prefix}")

if __name__ == "__main__": main()
