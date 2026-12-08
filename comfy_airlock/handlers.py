"""Route logic as plain functions. Tests call these without ComfyUI or aiohttp."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from comfy_airlock.gitclone import GitRejected
from comfy_airlock.paths import PathRejected, list_folder
from comfy_airlock.roots import root_label
from comfy_airlock.serialize import DISCLAIMER
from comfy_airlock.services import (
    ServiceError,
    manifest_from_body,
    scan_folder,
    scan_git_url,
    share_workflow,
    verify_folder,
)

Json = dict[str, object]


def handle_roots(roots: Mapping[str, Path]) -> tuple[int, Json]:
    listed = [{"id": root_id, "label": root_label(root_id)} for root_id in roots]
    payload: Json = {"disclaimer": DISCLAIMER, "roots": listed}
    if not listed:
        payload["note"] = "No custom_nodes or models directories are available."
    return 200, payload


def handle_list(root_id: object, relative: object, roots: Mapping[str, Path]) -> tuple[int, Json]:
    try:
        payload = list_folder(dict(roots), root_id, relative)
    except PathRejected as exc:
        return 400, {"error": str(exc)}
    payload["disclaimer"] = DISCLAIMER
    return 200, payload


def handle_scan(body: object, roots: Mapping[str, Path]) -> tuple[int, Json]:
    if not isinstance(body, dict):
        return 400, {"error": "request body must be a JSON object"}
    git_url = body.get("git_url")
    has_git = isinstance(git_url, str) and git_url.strip() != ""
    has_folder = "root" in body or "path" in body
    if has_git and has_folder:
        return 400, {"error": "pass a folder or a git URL, not both"}
    if git_url is not None and not isinstance(git_url, str):
        return 400, {"error": "git URL must be a string"}
    try:
        if has_git:
            assert isinstance(git_url, str)
            return 200, scan_git_url(git_url)
        root_id = body.get("root")
        relative = body.get("path", "")
        if not isinstance(root_id, str) or not isinstance(relative, str):
            return 400, {"error": "root and path must be strings"}
        return 200, scan_folder(roots, root_id, relative)
    except PathRejected as exc:
        return 400, {"error": str(exc)}
    except GitRejected as exc:
        return 400, {"error": str(exc)}
    except ServiceError as exc:
        return exc.status, {"error": str(exc)}


def handle_verify(
    body: object,
    roots: Mapping[str, Path],
    environ: Mapping[str, str],
    on_progress: object = None,
    transport: object = None,
) -> tuple[int, Json]:
    if not isinstance(body, dict):
        return 400, {"error": "request body must be a JSON object"}
    if "token" in body or "hf_token" in body or "HF_TOKEN" in body:
        return 400, {"error": "do not send a token; set HF_TOKEN in the server environment"}
    root_id = body.get("root")
    relative = body.get("path", "")
    if not isinstance(root_id, str) or not isinstance(relative, str):
        return 400, {"error": "root and path must be strings"}
    repo = body.get("repo")
    revision = body.get("revision")
    manifest_value = body.get("manifest")
    if repo is not None and not isinstance(repo, str):
        return 400, {"error": "repo id must be a string"}
    if revision is not None and not isinstance(revision, str):
        return 400, {"error": "revision must be a string"}
    has_repo = isinstance(repo, str) and repo.strip() != ""
    has_manifest = manifest_value not in (None, "")
    if has_repo and has_manifest:
        return 400, {"error": "pass either a repo id or a manifest, not both"}
    if not has_repo and not has_manifest:
        return 400, {"error": "pass a repo id or a manifest"}
    if has_manifest and isinstance(revision, str) and revision.strip() != "":
        return 400, {"error": "revision cannot be combined with a manifest"}
    try:
        manifest = manifest_from_body(manifest_value) if has_manifest else None
        payload = verify_folder(
            roots,
            root_id,
            relative,
            repo=repo if has_repo else None,
            revision=revision if isinstance(revision, str) and revision.strip() else None,
            manifest=manifest,
            environ=environ,
            on_progress=on_progress if callable(on_progress) else None,
            transport=transport,
        )
    except PathRejected as exc:
        return 400, {"error": str(exc)}
    except ServiceError as exc:
        return exc.status, {"error": str(exc)}
    return 200, payload


def handle_share(body: object) -> tuple[int, Json]:
    if not isinstance(body, dict):
        return 400, {"error": "request body must be a JSON object"}
    workflow = body.get("workflow")
    if isinstance(workflow, str):
        text = workflow
    elif isinstance(workflow, dict):
        text = json.dumps(workflow, ensure_ascii=False)
    else:
        return 400, {"error": "workflow must be a JSON object or a JSON string"}
    try:
        return 200, share_workflow(text)
    except ServiceError as exc:
        return exc.status, {"error": str(exc)}
