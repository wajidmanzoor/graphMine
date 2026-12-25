"""The vendored build must verify actual content and reject stale native caches."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def builder(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "deploy/tento"))
    spec = importlib.util.spec_from_file_location("tento_build", ROOT / "deploy/tento/build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "tento"
    api = root / "ladybug/tools/python_api"
    api.mkdir(parents=True)
    (api / "CMakeLists.txt").write_text("# fixture build entry\n")
    (root / "ladybug/engine.cpp").write_text("int example = 1;\n")
    return root


def test_clean_export_without_git_has_same_identity(builder, source, tmp_path):
    identity = builder.tree_identity(source / "ladybug")
    exported = tmp_path / "export"
    shutil.copytree(source, exported)
    for path in exported.rglob("*"):
        os.utime(path, (1, 1))
    cache = exported / "ladybug/__pycache__"
    cache.mkdir()
    (cache / "helper.cpython-312.pyc").write_bytes(b"irrelevant bytecode")
    assert not (exported / ".git").exists()
    builder.checked_source(exported, {"source_tree": identity})


@pytest.mark.parametrize("change", ["contents", "add", "delete", "rename", "executable"])
def test_source_changes_fail_before_compilation(builder, source, change):
    lock = {"source_tree": builder.tree_identity(source / "ladybug")}
    file = source / "ladybug/engine.cpp"
    if change == "contents":
        file.write_text("int example = 2;\n")
    elif change == "add":
        (file.parent / "extra.h").write_text("// unreviewed input\n")
    elif change == "delete":
        file.unlink()
    elif change == "rename":
        file.rename(file.with_name("other.cpp"))
    else:
        file.chmod(0o755)
    with pytest.raises(ValueError, match="content does not match"):
        builder.checked_source(source, lock)


def test_symlinked_source_is_rejected(builder, source, tmp_path):
    outside = tmp_path / "outside.cpp"
    outside.write_text("// outside the vendored tree\n")
    (source / "ladybug/link.cpp").symlink_to(outside)
    with pytest.raises(ValueError, match="non-regular"):
        builder.tree_identity(source / "ladybug")


@pytest.mark.parametrize("change", ["source_tree", "python_suffix", "missing_stamp"])
def test_native_cache_rejects_changed_or_unidentified_inputs(builder, tmp_path, change):
    lock = {"commit": "upstream", "source_tree": {"sha256": "a" * 64}}
    builder.checked_build_directory(tmp_path, lock, ".cp312.so")
    (tmp_path / "native").mkdir()
    if change == "source_tree":
        lock["source_tree"] = {"sha256": "b" * 64}
    elif change == "missing_stamp":
        (tmp_path / "source-identity.json").unlink()
    with pytest.raises(ValueError, match="new --build-dir"):
        builder.checked_build_directory(tmp_path, lock, ".cp313.so" if change == "python_suffix" else ".cp312.so")


def test_vendored_source_matches_lock_and_has_no_gitlink(builder):
    lock = json.loads(builder.LOCK_PATH.read_text())
    builder.checked_source(ROOT / "third_party/tento", lock)
    assert "patches" not in lock
    tracked = subprocess.check_output(
        ["git", "ls-files", "--stage", "--", "third_party/tento"], cwd=ROOT, text=True
    ).splitlines()
    assert tracked and all(not entry.startswith("160000 ") for entry in tracked)
    assert not (ROOT / "third_party/tento/.git").exists()


def test_paper_preparation_requires_external_inputs_before_creating_data(tmp_path):
    spec = importlib.util.spec_from_file_location("tento_prepare", ROOT / "deploy/tento/prepare_data.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    destination = tmp_path / "new-data"
    with pytest.raises(ValueError, match="not vendored"):
        module.prepare(destination, tmp_path / "missing-movies")
    assert not destination.exists()
