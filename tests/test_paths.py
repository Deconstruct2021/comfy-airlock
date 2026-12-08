"""Path containment. These tests do not import ComfyUI."""

import json

import pytest

from comfy_airlock.handlers import handle_list, handle_scan
from comfy_airlock.paths import PathRejected, _is_within, list_folder, resolve_within


def _roots(tmp_path):
    models = tmp_path / "models"
    custom = tmp_path / "custom_nodes"
    models.mkdir()
    custom.mkdir()
    return {"models": models, "custom_nodes": custom}


def test_empty_relative_is_the_root(tmp_path):
    root = tmp_path / "models"
    root.mkdir()
    assert resolve_within(root, "") == root.resolve()
    with pytest.raises(PathRejected, match="absolute"):
        resolve_within(root, "/")


def test_absolute_and_drive_paths_are_rejected(tmp_path):
    root = tmp_path / "models"
    root.mkdir()
    for relative in ("/etc/passwd", "C:/Windows", "\\\\server\\share", "~", str(tmp_path)):
        with pytest.raises(PathRejected, match="absolute"):
            resolve_within(root, relative)


def test_parent_segments_are_rejected(tmp_path):
    root = tmp_path / "models"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "secret.txt").write_text("no", encoding="utf-8")
    for relative in ("../outside", "checkpoints/../../outside", "..\\outside", "foo/../../../etc"):
        with pytest.raises(PathRejected, match="traversal"):
            resolve_within(root, relative)
    assert (outside / "secret.txt").read_text(encoding="utf-8") == "no"


def test_sibling_prefix_is_not_inside_the_root(tmp_path):
    root = tmp_path / "models"
    sibling = tmp_path / "models_evil"
    root.mkdir()
    sibling.mkdir()
    (sibling / "secret.txt").write_text("no", encoding="utf-8")
    assert _is_within(root, root)
    assert not _is_within(root, sibling)
    with pytest.raises(PathRejected):
        resolve_within(root, "../models_evil/secret.txt")


def test_missing_control_and_long_paths(tmp_path):
    root = tmp_path / "models"
    root.mkdir()
    with pytest.raises(PathRejected, match="does not exist"):
        resolve_within(root, "missing")
    with pytest.raises(PathRejected, match="control"):
        resolve_within(root, "bad\x00name")
    with pytest.raises(PathRejected, match="whitespace"):
        resolve_within(root, " checkpoints")
    with pytest.raises(PathRejected, match="too long"):
        resolve_within(root, "a" * 5000)
    (root / "file.txt").write_text("x", encoding="utf-8")
    with pytest.raises(PathRejected, match="not a directory"):
        resolve_within(root, "file.txt")


def test_nested_folder_and_trailing_slash(tmp_path):
    root = tmp_path / "models"
    nested = root / "checkpoints" / "example"
    nested.mkdir(parents=True)
    found = resolve_within(root, "checkpoints/example/")
    assert found == nested.resolve()
    assert _is_within(root, found)


def test_symlink_escape_is_rejected(tmp_path):
    root = tmp_path / "models"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "secret.txt").write_text("SENTINEL-OUTSIDE", encoding="utf-8")
    link = root / "escape"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are not available")
    with pytest.raises(PathRejected, match="escapes"):
        resolve_within(root, "escape")
    with pytest.raises(PathRejected, match="escapes"):
        resolve_within(root, "escape/secret.txt")


def test_symlink_inside_the_root_is_allowed(tmp_path):
    root = tmp_path / "models"
    inner = root / "checkpoints"
    inner.mkdir(parents=True)
    link = root / "alias"
    try:
        link.symlink_to(inner, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are not available")
    resolved = resolve_within(root, "alias")
    assert resolved == inner.resolve()
    assert _is_within(root, resolved)


def test_listing_omits_dot_dirs_and_escaping_links(tmp_path):
    root = tmp_path / "models"
    (root / "checkpoints").mkdir(parents=True)
    (root / ".hidden").mkdir()
    (root / "__pycache__").mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    link = root / "escape"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        link = None
    listed = list_folder({"models": root}, "models", "")
    names = [item["name"] for item in listed["directories"]]
    assert names == ["checkpoints"]
    assert listed["path"] == ""
    encoded = json.dumps(listed)
    assert str(tmp_path) not in encoded
    assert "SENTINEL" not in encoded
    if link is not None:
        assert "escape" not in names


def test_handler_rejects_traversal_without_echoing_the_target(tmp_path):
    roots = _roots(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("SENTINEL-OUTSIDE", encoding="utf-8")
    status, payload = handle_scan({"root": "models", "path": "../outside"}, roots)
    assert status == 400
    assert payload["error"] == "path traversal is not allowed"
    assert "SENTINEL-OUTSIDE" not in json.dumps(payload)
    assert str(outside) not in json.dumps(payload)
    status, payload = handle_list("models", "../outside", roots)
    assert status == 400
    status, payload = handle_scan({"root": "nope", "path": ""}, roots)
    assert status == 400
    assert payload["error"] == "unknown root"


def test_unknown_root_id_shape_is_rejected(tmp_path):
    roots = _roots(tmp_path)
    with pytest.raises(PathRejected, match="unknown root"):
        list_folder(roots, "../models", "")
