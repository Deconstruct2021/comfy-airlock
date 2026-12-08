"""Contain client paths inside the ComfyUI custom_nodes and models roots.

The check rejects absolute paths and ``..`` before it touches the filesystem.
It then resolves each component, including symlinks and Windows junctions, and
requires the real path to stay inside the real root.
"""

from __future__ import annotations

import os
from pathlib import Path

# Directories that are noise in the picker. Dot directories are skipped separately.
LIST_SKIP = {
    "__pycache__",
    "venv",
    "node_modules",
}

MAX_RELATIVE_LENGTH = 4096
MAX_LISTED_DIRECTORIES = 5000


class PathRejected(ValueError):
    """The client path is not a folder inside an allowed root."""


def resolve_within(root: Path, relative: str, *, require_directory: bool = True) -> Path:
    """Return the real path for ``relative`` under ``root``.

    ``relative`` uses forward slashes. An empty string selects the root itself.
    """

    parts = _relative_parts(relative)
    root_real = _real_directory(root, missing_message="allowed root is not a directory")
    current = root_real
    for index, part in enumerate(parts):
        nxt = current / part
        try:
            exists = nxt.exists() or nxt.is_symlink()
        except OSError as exc:
            raise PathRejected("path escapes the allowed root") from exc
        if not exists:
            raise PathRejected("path does not exist")
        try:
            resolved = Path(os.path.realpath(nxt))
        except (OSError, ValueError) as exc:
            raise PathRejected("path escapes the allowed root") from exc
        if not _is_within(root_real, resolved):
            raise PathRejected("path escapes the allowed root")
        is_last = index == len(parts) - 1
        if require_directory or not is_last:
            if not resolved.is_dir():
                raise PathRejected("path is not a directory")
        current = resolved
    if require_directory and not current.is_dir():
        raise PathRejected("path is not a directory")
    return current


def display_relative(root: Path, path: Path) -> str:
    """Relative posix path of ``path`` inside ``root``. Empty string is the root."""

    root_real = Path(os.path.realpath(root))
    path_real = Path(os.path.realpath(path))
    rel = path_real.relative_to(root_real)
    text = rel.as_posix()
    if text == ".":
        return ""
    return text


def folder_label(root_id: str, root: Path, path: Path) -> str:
    """Label shown to the browser. It is the root id plus a relative path."""

    rel = display_relative(root, path)
    if not rel:
        return root_id
    return f"{root_id}/{rel}"


def get_root(roots: dict[str, Path], root_id: object) -> Path:
    if not isinstance(root_id, str) or root_id not in roots:
        raise PathRejected("unknown root")
    return Path(roots[root_id])


def list_folder(roots: dict[str, Path], root_id: object, relative: object) -> dict[str, object]:
    """List the next directory level. Escaping symlinks are omitted."""

    if not isinstance(relative, str):
        raise PathRejected("path must be a string")
    root = get_root(roots, root_id)
    current = resolve_within(root, relative, require_directory=True)
    rel = display_relative(root, current)
    try:
        children = list(current.iterdir())
    except OSError as exc:
        raise PathRejected("could not list the folder") from exc
    directories: list[dict[str, str]] = []
    for child in children:
        if not _listable_name(child.name):
            continue
        child_rel = f"{rel}/{child.name}" if rel else child.name
        try:
            resolve_within(root, child_rel, require_directory=True)
        except PathRejected:
            continue
        directories.append({"name": child.name, "path": child_rel})
    directories.sort(key=lambda item: item["name"].casefold())
    truncated = len(directories) > MAX_LISTED_DIRECTORIES
    if truncated:
        directories = directories[:MAX_LISTED_DIRECTORIES]
    return {
        "root": root_id,
        "path": rel,
        "directories": directories,
        "truncated": truncated,
    }


def _relative_parts(relative: object) -> list[str]:
    if not isinstance(relative, str):
        raise PathRejected("path must be a string")
    if len(relative) > MAX_RELATIVE_LENGTH:
        raise PathRejected("path is too long")
    if any(char in relative for char in ("\x00", "\n", "\r")):
        raise PathRejected("path contains a control character")
    if relative != relative.strip():
        raise PathRejected("path must not have leading or trailing whitespace")
    normalized = relative.replace("\\", "/")
    if normalized.startswith("/") or normalized.startswith("~"):
        raise PathRejected("absolute paths are not allowed")
    if len(normalized) >= 2 and normalized[1] == ":":
        raise PathRejected("absolute paths are not allowed")
    parts = [part for part in normalized.split("/") if part != ""]
    if any(part in {".", ".."} for part in parts):
        raise PathRejected("path traversal is not allowed")
    return parts


def _real_directory(path: Path, *, missing_message: str) -> Path:
    try:
        real = Path(os.path.realpath(path))
    except (OSError, ValueError) as exc:
        raise PathRejected(missing_message) from exc
    if not real.is_dir():
        raise PathRejected(missing_message)
    return real


def _is_within(root: Path, candidate: Path) -> bool:
    """True when the real ``candidate`` is ``root`` or a descendant of it."""

    try:
        root_real = os.path.realpath(root)
        cand_real = os.path.realpath(candidate)
        common = os.path.commonpath((root_real, cand_real))
    except (OSError, ValueError):
        return False
    return common == root_real


def _listable_name(name: str) -> bool:
    if not name or name in {".", ".."} or name in LIST_SKIP:
        return False
    if name.startswith("."):
        return False
    if any(char in name for char in "/\\\x00\n\r"):
        return False
    return True
