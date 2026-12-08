"""Clone a git URL into a caller-supplied directory.

The clone is the only use of git. The command does not run install scripts,
does not recurse into submodules, and does not import the cloned tree.
``protocol.file.allow=never`` blocks a redirect from an https URL onto a
local path. Hooks come from an empty directory, not from the user's template.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

CLONE_TIMEOUT_SECONDS = 120

_LOOPBACK = {"localhost", "127.0.0.1", "0.0.0.0", "::1"}


class GitRejected(ValueError):
    """The URL is not an https git URL this extension will clone."""


class CloneFailed(RuntimeError):
    """git did not produce a checkout. Nothing was installed."""


def validate_git_url(url: object) -> str:
    """Return ``url`` when it is an https URL without credentials."""

    if not isinstance(url, str):
        raise GitRejected("git URL must be a string")
    if not url or len(url) > 512:
        raise GitRejected("git URL is empty or too long")
    if any(char in url for char in "\x00\r\n\t "):
        raise GitRejected("git URL must not contain whitespace or control characters")
    if "%" in url:
        raise GitRejected("git URL must not contain percent-encoding")
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise GitRejected("git URL must use https")
    if parts.username or parts.password or "@" in parts.netloc:
        raise GitRejected("git URL must not include credentials")
    if parts.query or parts.fragment:
        raise GitRejected("git URL must not include a query or fragment")
    host = parts.hostname
    if not host or host.lower() in _LOOPBACK:
        raise GitRejected("git URL host is not allowed")
    if not parts.path or parts.path == "/":
        raise GitRejected("git URL must include a repository path")
    segments = [segment for segment in parts.path.split("/") if segment != ""]
    if any(segment in {".", ".."} for segment in segments):
        raise GitRejected("git URL path is not allowed")
    rebuilt = "https://" + parts.netloc + parts.path
    if rebuilt != url:
        raise GitRejected("git URL must not include credentials or extra parts")
    return url


def git_subprocess_env(scratch: Path) -> dict[str, str]:
    """Environment for git. The process environment's HF_TOKEN is not copied."""

    config = scratch / "gitconfig"
    config.write_text("", encoding="utf-8")
    env = {
        "PATH": os.environ.get("PATH", ""),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": str(config),
        "GIT_CONFIG_COUNT": "0",
        "GCM_INTERACTIVE": "Never",
        "HOME": str(scratch),
        "USERPROFILE": str(scratch),
    }
    if os.name == "nt":
        for key in ("SYSTEMROOT", "WINDIR", "PATHEXT", "COMSPEC", "TEMP", "TMP"):
            value = os.environ.get(key)
            if value:
                env[key] = value
    else:
        env["TMPDIR"] = str(scratch)
    return env


def git_clone_argv(url: str, dest: Path, hooks: Path, template: Path) -> list[str]:
    """Argument list for one clone. ``url`` must already have been validated."""

    return [
        "git",
        "-c",
        "core.hooksPath=" + str(hooks),
        "-c",
        "credential.helper=",
        "-c",
        "protocol.file.allow=never",
        "-c",
        "protocol.ext.allow=never",
        "-c",
        "filter.lfs.smudge=",
        "-c",
        "filter.lfs.process=",
        "-c",
        "filter.lfs.required=false",
        "-c",
        "submodule.recurse=false",
        "clone",
        "--depth",
        "1",
        "--single-branch",
        "--no-tags",
        "--no-recurse-submodules",
        "--template",
        str(template),
        "--",
        url,
        str(dest),
    ]


def clone_repository(url: str, dest: Path) -> None:
    """Clone ``url`` into ``dest``. ``dest`` must not already exist."""

    checked = validate_git_url(url)
    _clone(checked, dest)


def _clone(url: str, dest: Path) -> None:
    git = shutil.which("git")
    if git is None:
        raise CloneFailed("git is not available on PATH. Nothing was installed.")
    scratch = dest.parent
    hooks = scratch / "no-hooks"
    template = scratch / "git-template"
    hooks.mkdir(parents=True, exist_ok=True)
    template.mkdir(parents=True, exist_ok=True)
    argv = git_clone_argv(url, dest, hooks, template)
    argv[0] = git
    try:
        completed = subprocess.run(
            argv,
            env=git_subprocess_env(scratch),
            cwd=str(scratch),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=CLONE_TIMEOUT_SECONDS,
            check=False,
            start_new_session=True,
        )
    except subprocess.TimeoutExpired as exc:
        raise CloneFailed("the clone timed out and was deleted. Nothing was installed.") from exc
    except OSError as exc:
        raise CloneFailed("git could not be started. Nothing was installed.") from exc
    if completed.returncode != 0 or not dest.is_dir():
        detail = _redact_git_output(completed.stderr or completed.stdout or "", scratch)
        message = "git clone failed and the temporary folder was deleted. Nothing was installed."
        if detail:
            message = f"{message} git said: {detail}"
        raise CloneFailed(message)


def _redact_git_output(text: str, scratch: Path) -> str:
    redacted = text.replace(str(scratch), "<temp>")
    for key in ("HOME", "USERPROFILE"):
        home = os.environ.get(key)
        if home and len(home) >= 3:
            redacted = redacted.replace(home, "<home>")
    redacted = redacted.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(redacted) > 500:
        redacted = redacted[-500:]
    return redacted
