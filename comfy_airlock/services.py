"""Call the vendored tools. No ComfyUI import, and no writes outside a temp dir."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from collections.abc import Callable, Mapping

from comfy_airlock.gitclone import CloneFailed, GitRejected, clone_repository
from comfy_airlock.paths import PathRejected, _is_within, folder_label, get_root, resolve_within
from comfy_airlock.serialize import compact_progress, serialize_scan, serialize_share, serialize_verify
from comfy_workflow_tidy.needs import needs_text
from comfy_workflow_tidy.tidy import Options, TidyError, tidy_text
from hf_verify.cache_layout import resolve_layout
from hf_verify.compare import compare_files
from hf_verify.errors import CheckError, HubError, UsageError
from hf_verify.hub import fetch_listing, token_from_env
from hf_verify.manifest import load_manifest
from hf_verify.progress import Progress
from hf_verify.records import Listing, Report

MAX_DOCUMENT_BYTES = 32 * 1024 * 1024

ProgressFn = Callable[[dict[str, object]], None]


class ServiceError(Exception):
    """A request failed with a message that can be shown in the panel."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class RecordingProgress(Progress):
    """Record hashing progress and forward each event to an optional callback."""

    def __init__(self, on_progress: ProgressFn | None = None) -> None:
        super().__init__(stream=_Silent())
        self.events: list[dict[str, object]] = []
        self._on_progress = on_progress

    def update(self, path: str, done: int, total: int) -> None:
        super().update(path, done, total)
        percent = 100 if total <= 0 else min(100, (done * 100) // total)
        event: dict[str, object] = {
            "path": path,
            "done": done,
            "total": total,
            "percent": percent,
        }
        self.events.append(event)
        if self._on_progress is None:
            return
        try:
            self._on_progress(event)
        except Exception:
            return


class _Silent:
    """Stand-in for stderr. Hash progress is delivered through the callback."""

    def isatty(self) -> bool:
        return False

    def write(self, text: str) -> int:
        return len(text)

    def flush(self) -> None:
        return None


def scan_folder(roots: Mapping[str, Path], root_id: object, relative: object) -> dict[str, object]:
    if not isinstance(relative, str):
        raise PathRejected("path must be a string")
    root = get_root(dict(roots), root_id)
    path = resolve_within(root, relative, require_directory=True)
    if not _is_within(root, path):
        raise PathRejected("path escapes the allowed root")
    from model_airlock.scanner import scan_path

    try:
        result = scan_path(path)
    except FileNotFoundError as exc:
        raise PathRejected("path does not exist") from exc
    except OSError as exc:
        raise ServiceError("could not scan the folder") from exc
    return serialize_scan(result, label=folder_label(str(root_id), root, path), source="folder")


def scan_git_url(url: str) -> dict[str, object]:
    """Clone ``url`` into a temp dir, scan it, and delete the clone."""

    scratch = Path(tempfile.mkdtemp(prefix="comfy-airlock-"))
    try:
        dest = scratch / "repo"
        try:
            clone_repository(url, dest)
        except GitRejected:
            raise
        except CloneFailed as exc:
            raise ServiceError(str(exc)) from exc
        if not dest.is_dir() or not _is_within(scratch, dest):
            raise ServiceError("clone escaped the temporary folder and was deleted")
        from model_airlock.scanner import scan_path

        try:
            result = scan_path(dest)
        except OSError as exc:
            raise ServiceError("could not scan the clone") from exc
        return serialize_scan(result, label=url, source="git")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def verify_folder(
    roots: Mapping[str, Path],
    root_id: object,
    relative: object,
    *,
    repo: str | None,
    revision: str | None,
    manifest: Listing | None,
    environ: Mapping[str, str],
    on_progress: ProgressFn | None = None,
    transport: object = None,
) -> dict[str, object]:
    if not isinstance(relative, str):
        raise PathRejected("path must be a string")
    root = get_root(dict(roots), root_id)
    folder = resolve_within(root, relative, require_directory=True)
    if manifest is not None:
        listing = manifest
        source = "manifest"
        try:
            layout = resolve_layout(folder, revision=listing.revision, commit=listing.commit)
        except UsageError as exc:
            raise ServiceError(str(exc)) from exc
    else:
        if not repo:
            raise ServiceError("pass a repo id or a manifest")
        chosen_revision = revision or "main"
        try:
            layout = resolve_layout(folder, revision=chosen_revision)
            token = token_from_env(environ)
            listing = fetch_listing(
                repo,
                chosen_revision,
                token=token,
                transport=transport,  # type: ignore[arg-type]
            )
        except UsageError as exc:
            raise ServiceError(str(exc)) from exc
        except HubError as exc:
            raise ServiceError(str(exc), status=502) from exc
        source = "hub"
    if not _is_within(root, layout.scan_root):
        raise PathRejected("path escapes the allowed root")
    progress = RecordingProgress(on_progress)
    try:
        files = compare_files(listing.files, layout.scan_root, layout.path_prefix, progress)
    except (CheckError, HubError) as exc:
        raise ServiceError(str(exc)) from exc
    report = Report(
        repo_id=listing.repo_id,
        revision=listing.revision,
        commit=listing.commit,
        source=source,
        files=tuple(files),
    )
    return serialize_verify(report, compact_progress(progress.events))


def load_manifest_text(text: str) -> Listing:
    """Parse manifest JSON from memory by handing hf-verify a temp file."""

    if not isinstance(text, str):
        raise ServiceError("manifest must be JSON text")
    raw = text.encode("utf-8")
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise ServiceError("manifest is larger than hf-verify will read")
    handle = tempfile.NamedTemporaryFile(prefix="comfy-airlock-manifest-", suffix=".json", delete=False)
    path = Path(handle.name)
    try:
        handle.write(raw)
        handle.close()
        try:
            return load_manifest(path)
        except UsageError as exc:
            raise ServiceError(str(exc)) from exc
    finally:
        handle.close()
        try:
            os.unlink(path)
        except OSError:
            pass


def share_workflow(text: str) -> dict[str, object]:
    if not isinstance(text, str):
        raise ServiceError("workflow must be JSON")
    raw = text.encode("utf-8")
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise ServiceError("workflow is larger than 32 MB")
    try:
        tidy_report = tidy_text(text, Options(share=True))
        needs_report = needs_text(tidy_report.text)
    except TidyError as exc:
        raise ServiceError(str(exc)) from exc
    return serialize_share(tidy_report, needs_report)


def manifest_from_body(value: object) -> Listing:
    if isinstance(value, str):
        return load_manifest_text(value)
    if isinstance(value, dict):
        return load_manifest_text(json.dumps(value))
    raise ServiceError("manifest must be a JSON object or a JSON string")
