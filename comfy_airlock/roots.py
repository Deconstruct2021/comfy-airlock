"""Locate the ComfyUI custom_nodes and models directories.

Discovery imports ComfyUI's ``folder_paths`` only when a route asks for roots.
Tests pass an explicit mapping and do not import ComfyUI.
"""

from __future__ import annotations

from pathlib import Path


def collect_roots(models_dir: object, custom_node_dirs: object) -> dict[str, Path]:
    """Build root ids from the directories ComfyUI reports.

    The first existing directory of each kind is ``models`` or ``custom_nodes``.
    Further directories are ``models-2``, ``custom_nodes-2``, and so on.
    Ids are stable for one process only in the sense that ComfyUI's own order
    is preserved. Absolute paths are not part of the id.
    """

    roots: dict[str, Path] = {}
    roots.update(_assign("models", [models_dir] if isinstance(models_dir, (str, Path)) else []))
    if isinstance(custom_node_dirs, (list, tuple)):
        roots.update(_assign("custom_nodes", list(custom_node_dirs)))
    return roots


def root_label(root_id: str) -> str:
    if root_id in {"models", "custom_nodes"}:
        return root_id
    prefix, _, number = root_id.rpartition("-")
    if prefix in {"models", "custom_nodes"} and number.isdigit():
        return f"{prefix} ({number})"
    return root_id


def discover_roots() -> dict[str, Path]:
    """Read ComfyUI's configured directories. Returns an empty map if it cannot."""

    try:
        import folder_paths
    except Exception:
        return {}
    models = getattr(folder_paths, "models_dir", None)
    try:
        custom_nodes = folder_paths.get_folder_paths("custom_nodes")
    except Exception:
        custom_nodes = []
    return collect_roots(models, custom_nodes)


def _assign(kind: str, raw_paths: list[object]) -> dict[str, Path]:
    found: list[Path] = []
    seen: set[str] = set()
    for raw in raw_paths:
        if not isinstance(raw, (str, Path)):
            continue
        path = Path(raw)
        try:
            if not path.is_dir():
                continue
            real = path.resolve()
        except OSError:
            continue
        key = str(real)
        if key in seen:
            continue
        seen.add(key)
        found.append(real)
    assigned: dict[str, Path] = {}
    for index, path in enumerate(found):
        root_id = kind if index == 0 else f"{kind}-{index + 1}"
        assigned[root_id] = path
    return assigned
