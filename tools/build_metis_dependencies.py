#!/usr/bin/env python3
"""Build unchanged METIS/GKlib once and reuse their verified static package."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

PINS = {"metis": "f86e4e1cd6f891a22676845f6f38a278b028919c",
        "gklib": "a4aeab508ee27ae102ce9b5fcc268615d07eb400"}
OPTIONS = {"SHARED": "OFF", "OPENMP": "OFF", "GKLIB_BUILD_APPS": "OFF",
           "CMAKE_INSTALL_LIBDIR": "lib", "LTO": "OFF", "VALGRIND": "ON"}

def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--cc", required=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--print-prefix", action="store_true")
    args = parser.parse_args()
    identity = {"pins": PINS, "options": OPTIONS, "index_bits": 64, "real_bits": 64,
                "compiler": str(Path(args.cc).resolve()),
                "compiler_version": subprocess.check_output([args.cc, "--version"], text=True),
                "recipe_sha256": sha(__file__)}
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:24]
    directory = args.cache.resolve() / ("metis-" + key)
    prefix = directory / "install"
    if args.print_prefix:
        print(prefix)
        return
    directory.mkdir(parents=True, exist_ok=True)
    sources = {}
    for name, pin in PINS.items():
        upstream = args.source_root.resolve() / name / "upstream"
        revision = subprocess.check_output(["git", "-C", upstream, "rev-parse", "HEAD"], text=True).strip()
        if revision != pin:
            raise SystemExit(f"{name} must be initialized at {pin}")
        changes = subprocess.check_output(["git", "-C", upstream, "status", "--porcelain", "--untracked-files=all", "--", "."], text=True)
        if changes:
            raise SystemExit(f"{name} requires an unchanged pinned source tree")
        names = subprocess.check_output(["git", "-C", upstream, "ls-files"], text=True).splitlines()
        sources[name] = {path: sha(upstream / path) for path in names if (upstream / path).is_file()}
    manifest = prefix / "graphmine-build.json"
    if manifest.exists():
        saved = json.loads(manifest.read_text())
        if saved["identity"] != identity or saved["source_files"] != sources:
            raise SystemExit("Cached METIS package has mismatched source/build identity")
        for name, digest in saved["installed_files"].items():
            if sha(prefix / name) != digest:
                raise SystemExit(f"Cached METIS package changed: {name}")
        print(f"Reusing verified METIS dependencies: {prefix}")
        return
    environment = dict(os.environ)
    for name in ["gklib", "metis"]:
        source = directory / (name + "-source")
        # Source copies keep upstream's generated-header/configuration writes
        # away from the pinned checkout. Every tracked byte is checked below.
        shutil.copytree(args.source_root.resolve() / name / "upstream", source,
                        ignore=shutil.ignore_patterns(".git"), dirs_exist_ok=True)
        build = directory / (name + "-build")
        options = dict(OPTIONS)
        if name == "metis":
            options["GKLIB_PATH"] = str(prefix)
            generated = source / "build/xinclude"
            generated.mkdir(parents=True, exist_ok=True)
            (generated / "metis.h").write_text("#define IDXTYPEWIDTH 64\n#define REALTYPEWIDTH 64\n" + (source / "include/metis.h").read_text())
            shutil.copy2(source / "include/CMakeLists.txt", generated / "CMakeLists.txt")
        commands = [
            ["cmake", "-S", source, "-B", build, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
             f"-DCMAKE_C_COMPILER={args.cc}", f"-DCMAKE_INSTALL_PREFIX={prefix}", f"-DCMAKE_PREFIX_PATH={prefix}",
             *[f"-D{k}={v}" for k, v in options.items()]],
            ["cmake", "--build", build, "--parallel", str(args.jobs)],
            ["cmake", "--install", build],
        ]
        for step, command in zip(["configure", "build", "install"], commands):
            log = directory / (name + "-" + step + ".log")
            with log.open("w") as output:
                result = subprocess.run(command, env=environment, stdout=output, stderr=subprocess.STDOUT)
            if result.returncode:
                raise SystemExit(f"{name} {step} failed; see {log}")
        for path, digest in sources[name].items():
            if sha(source / path) != digest:
                raise SystemExit(f"Upstream configuration changed a pinned source byte: {name}/{path}")
        notice = prefix / "share/graphmine/licenses" / name
        notice.mkdir(parents=True, exist_ok=True)
        for relative in (["LICENSE"] if name == "metis" else ["LICENSE.txt"]):
            target = notice / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / relative, target)
    files = {str(p.relative_to(prefix)): sha(p) for p in sorted(prefix.rglob("*")) if p.is_file()}
    manifest.write_text(json.dumps({"identity": identity, "source_files": sources, "installed_files": files,
                                    "upstream_copies_unchanged": True}, indent=2) + "\n")
    print(f"Built verified METIS dependencies: {prefix}")

if __name__ == "__main__":
    main()
