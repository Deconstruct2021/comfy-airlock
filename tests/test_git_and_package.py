"""Git URL rules, clone flags, and packaging. No network and no ComfyUI."""

import ast
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from comfy_airlock.gitclone import (
    git_clone_argv,
    git_subprocess_env,
    validate_git_url,
    GitRejected,
)
from comfy_airlock.handlers import handle_scan
from comfy_airlock.roots import collect_roots, root_label
from comfy_airlock.services import scan_folder

ROOT = Path(__file__).resolve().parents[1]


def test_git_urls():
    assert validate_git_url("https://example.com/org/custom-node.git") == (
        "https://example.com/org/custom-node.git"
    )
    assert validate_git_url("https://example.com/org/custom-node")
    rejected = [
        "http://example.com/org/custom-node.git",
        "https://user:secret@example.com/org/custom-node.git",
        "https://example.com/org/custom-node.git?token=1",
        "file:///tmp/repo",
        "git@example.com:org/custom-node.git",
        "https://example.com/org/../custom-node.git",
        "https://localhost/org/custom-node.git",
        "https://example.com",
        "https://example.com/a%2e%2e/b",
        "",
    ]
    for url in rejected:
        with pytest.raises(GitRejected):
            validate_git_url(url)


def test_clone_argv_does_not_install_or_recurse(tmp_path):
    dest = tmp_path / "repo"
    hooks = tmp_path / "hooks"
    template = tmp_path / "template"
    argv = git_clone_argv("https://example.com/org/custom-node.git", dest, hooks, template)
    text = " ".join(argv)
    assert argv[0] == "git"
    assert "--no-recurse-submodules" in argv
    assert "--depth" in argv
    assert "1" in argv
    assert "protocol.file.allow=never" in text
    assert "credential.helper=" in text
    assert "submodule.recurse=false" in text
    assert "--" in argv
    for banned in ("install", "pip", "python", "bash", "sh"):
        assert banned not in argv


def test_git_env_does_not_carry_a_token(monkeypatch, tmp_path):
    monkeypatch.setenv("HF_TOKEN", "hf-test-token-not-real")
    monkeypatch.setenv("PATH", os.environ.get("PATH", ""))
    env = git_subprocess_env(tmp_path)
    assert "HF_TOKEN" not in env
    assert "hf-test-token-not-real" not in " ".join(env.values())
    assert env["HOME"] == str(tmp_path)
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"


def test_folder_scan_does_not_spawn_a_process(monkeypatch, tmp_path):
    root = tmp_path / "custom_nodes"
    node = root / "example_node"
    node.mkdir(parents=True)
    (node / "notes.py").write_text("trust_remote_code = True\n", encoding="utf-8")

    def refuse(*_args, **_kwargs):
        raise AssertionError("a process was started")

    monkeypatch.setattr(subprocess, "run", refuse)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    payload = scan_folder({"custom_nodes": root}, "custom_nodes", "example_node")
    assert payload["groups"]["high"]
    assert any(item["rule"] == "python.trust_remote_code" for item in payload["groups"]["high"])


def test_scan_route_rejects_a_non_https_url_without_cloning(tmp_path):
    status, payload = handle_scan({"git_url": "file:///tmp/repo"}, {})
    assert status == 400
    assert "https" in payload["error"]
    status, payload = handle_scan(
        {"git_url": "https://example.com/org/name.git", "root": "models"},
        {},
    )
    assert status == 400
    assert payload["error"] == "pass a folder or a git URL, not both"


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_clone_flags_do_not_run_hooks_or_install_scripts(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    _git(source, "init", "-b", "main")
    (source / "install.py").write_text(
        "open('executed-marker', 'w').write('x')\n",
        encoding="utf-8",
    )
    (source / "install.sh").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    (source / "README.md").write_text("synthetic\n", encoding="utf-8")
    hook = source / ".git" / "hooks" / "post-checkout"
    hook.write_text("#!/bin/sh\ntouch executed-marker\n", encoding="utf-8")
    hook.chmod(0o755)
    _git(source, "add", "install.py", "install.sh", "README.md")
    _git(source, "commit", "-m", "synthetic")

    dest = tmp_path / "repo"
    hooks = tmp_path / "no-hooks"
    template = tmp_path / "git-template"
    hooks.mkdir()
    template.mkdir()
    url = source.as_uri()
    argv = git_clone_argv(url, dest, hooks, template)
    argv = ["protocol.file.allow=always" if item == "protocol.file.allow=never" else item for item in argv]
    env = git_subprocess_env(tmp_path)
    env["GIT_CONFIG_COUNT"] = "0"
    completed = subprocess.run(
        argv,
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert (dest / "install.py").is_file()
    assert not (dest / "executed-marker").exists()
    assert not (source / "executed-marker").exists()
    payload = scan_folder({"custom_nodes": tmp_path}, "custom_nodes", "repo")
    assert not (dest / "executed-marker").exists()
    assert payload["source"] == "folder"


def test_root_ids_do_not_include_absolute_paths(tmp_path):
    models = tmp_path / "models"
    first = tmp_path / "custom_one"
    second = tmp_path / "custom_two"
    for path in (models, first, second):
        path.mkdir()
    roots = collect_roots(models, [first, second, first])
    assert list(roots) == ["models", "custom_nodes", "custom_nodes-2"]
    assert root_label("custom_nodes-2") == "custom_nodes (2)"
    assert str(tmp_path) not in " ".join(roots)


def test_packaging_files():
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    requirement_lines = [
        line.strip()
        for line in requirements.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert requirement_lines == []
    assert "git+" not in requirements
    assert "git+https" not in requirements
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'PublisherId = "deconstruct"' in pyproject
    assert 'name = "comfy-airlock"' in pyproject
    assert 'requires-python = ">=3.10"' in pyproject
    init = (ROOT / "__init__.py").read_text(encoding="utf-8")
    assert 'WEB_DIRECTORY = "./js"' in init
    assert "NODE_CLASS_MAPPINGS" in init
    ast.parse((ROOT / "comfy_airlock" / "routes.py").read_text(encoding="utf-8"))
    vendor = (ROOT / "vendor" / "VENDOR.md").read_text(encoding="utf-8")
    assert "3acc67a14357f0472c06033446614ae59834b7ec" in vendor
    assert "f43a90b95a5a2608c6031303ffb7ef6e43b9d1bb" in vendor
    assert "a358c70c41dfae017dd86a5db54e215dd9a3db69" in vendor
    for name in ("model_airlock", "hf_verify", "comfy_workflow_tidy"):
        license_text = (ROOT / "vendor" / name / "LICENSE").read_text(encoding="utf-8")
        assert "Copyright (c) 2026 Deconstruct" in license_text
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    assert "contents: read" in workflow
    assert "ubuntu-latest" in workflow
    assert "windows-latest" in workflow
    assert "macos-latest" in workflow
    assert '"3.10"' in workflow
    assert '"3.12"' in workflow


def _git(repo: Path, *args: str) -> None:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "Example",
            "GIT_AUTHOR_EMAIL": "example",
            "GIT_COMMITTER_NAME": "Example",
            "GIT_COMMITTER_EMAIL": "example",
        },
    )
    if completed.returncode != 0:
        raise AssertionError(completed.stderr or completed.stdout)
