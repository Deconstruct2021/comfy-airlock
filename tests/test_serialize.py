"""Result payloads. Fixtures are synthetic and the tests do not import ComfyUI."""

import hashlib
import json
from pathlib import Path

from comfy_airlock.handlers import handle_scan, handle_share, handle_verify
from comfy_airlock.serialize import DISCLAIMER, serialize_scan
from model_airlock.constants import DISCLAIMER as UPSTREAM_DISCLAIMER
from model_airlock.scanner import scan_path

TOKEN = "hf-test-token-not-real"


def _workflow():
    return {
        "last_node_id": 2,
        "last_link_id": 0,
        "version": 0.4,
        "extra": {"ds": {"scale": 1, "offset": [0, 0]}},
        "nodes": [
            {
                "id": 2,
                "type": "ExampleCustom",
                "pos": [1.2, 3.4],
                "size": [10, 10],
                "widgets_values": ["C:/models/model.safetensors"],
            },
            {
                "id": 1,
                "type": "CheckpointLoaderSimple",
                "pos": [10.5, 20],
                "size": [100, 50],
                "widgets_values": ["C:/models/model.safetensors"],
            },
        ],
        "links": [],
    }


def _manifest():
    good = hashlib.sha256(b"hello").hexdigest()
    wrong = hashlib.sha256(b"xxxx").hexdigest()
    return {
        "format": "hf-verify-manifest",
        "version": 1,
        "repo_id": "example/model-name",
        "revision": "main",
        "commit": "a" * 40,
        "files": [
            {"path": "weights.bin", "size": 5, "sha256": good},
            {"path": "readme.txt", "size": 3, "sha256": None},
            {"path": "missing.bin", "size": 1, "sha256": None},
            {"path": "wrong.bin", "size": 4, "sha256": wrong},
            {"path": "short.bin", "size": 9, "sha256": None},
        ],
    }


def _model_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "models" / "example"
    folder.mkdir(parents=True)
    (folder / "weights.bin").write_bytes(b"hello")
    (folder / "readme.txt").write_bytes(b"abc")
    (folder / "wrong.bin").write_bytes(b"abcd")
    (folder / "short.bin").write_bytes(b"ab")
    (folder / "extra.bin").write_bytes(b"zz")
    return folder


def test_disclaimer_matches_model_airlock():
    assert DISCLAIMER == UPSTREAM_DISCLAIMER
    panel = Path("js/airlock.js").read_text(encoding="utf-8")
    assert DISCLAIMER in panel


def test_empty_scan_leaves_the_risk_unknown(tmp_path):
    folder = tmp_path / "models" / "plain"
    folder.mkdir(parents=True)
    (folder / "readme.txt").write_text("hello\n", encoding="utf-8")
    status, payload = handle_scan({"root": "models", "path": "plain"}, {"models": tmp_path / "models"})
    assert status == 200
    assert payload["findings"] == []
    assert payload["highest_severity"] == "none"
    assert payload["note"] == "No risk signals matched these checks. The risk is still unknown."
    assert payload["disclaimer"] == DISCLAIMER


def test_scan_serialization_groups_findings_and_hides_the_absolute_path(tmp_path):
    folder = tmp_path / "custom_nodes" / "example_node"
    folder.mkdir(parents=True)
    (folder / "install.py").write_text(
        "open('executed-marker', 'w').write('x')\n",
        encoding="utf-8",
    )
    (folder / "requirements.txt").write_text(
        "example-node @ git+https://example.com/example-node.git\n",
        encoding="utf-8",
    )
    roots = {"custom_nodes": tmp_path / "custom_nodes"}
    status, payload = handle_scan({"root": "custom_nodes", "path": "example_node"}, roots)
    assert status == 200
    assert payload["disclaimer"] == DISCLAIMER
    assert payload["target"] == "custom_nodes/example_node"
    assert payload["source"] == "folder"
    assert payload["groups"]["high"]
    assert any(item["rule"] == "install.remote_requirement" for item in payload["groups"]["high"])
    assert payload["note"] == "Signals are grouped by severity. They are not a verdict."
    assert "is safe" not in json.dumps(payload).lower()
    assert "safe to" not in json.dumps(payload).lower()
    assert not (folder / "executed-marker").exists()
    encoded = json.dumps(payload)
    assert str(tmp_path) not in encoded
    assert str(folder) not in encoded

    result = scan_path(folder)
    replaced = serialize_scan(result, label="https://example.com/org/example-node.git", source="git")
    assert replaced["target"] == "https://example.com/org/example-node.git"
    assert str(folder) not in json.dumps(replaced)


def test_scan_does_not_read_a_symlinked_directory(tmp_path):
    root = tmp_path / "models"
    pack = root / "pack"
    outside = tmp_path / "outside"
    pack.mkdir(parents=True)
    outside.mkdir()
    (outside / "secret.txt").write_text("SENTINEL-OUTSIDE", encoding="utf-8")
    link = pack / "escape"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are not available")
    status, payload = handle_scan({"root": "models", "path": "pack"}, {"models": root})
    assert status == 200
    assert "SENTINEL-OUTSIDE" not in json.dumps(payload)


def test_verify_serialization_covers_each_result_kind(tmp_path):
    folder = _model_folder(tmp_path)
    roots = {"models": tmp_path / "models"}
    seen = []

    def on_progress(event):
        seen.append(event)

    status, payload = handle_verify(
        {"root": "models", "path": "example", "manifest": _manifest()},
        roots,
        environ={},
        on_progress=on_progress,
        transport=lambda *_args: (_ for _ in ()).throw(AssertionError("network")),
    )
    assert status == 200
    assert payload["disclaimer"] == DISCLAIMER
    assert payload["source"] == "manifest"
    assert payload["result"] == "problems found"
    assert [item["path"] for item in payload["groups"]["ok"]] == ["weights.bin"]
    assert [item["path"] for item in payload["groups"]["size_only"]] == ["readme.txt"]
    assert [item["path"] for item in payload["groups"]["missing"]] == ["missing.bin"]
    mismatch = {item["path"]: item["status"] for item in payload["groups"]["mismatch"]}
    assert mismatch["wrong.bin"] == "hash-mismatch"
    assert mismatch["short.bin"] == "size-mismatch"
    assert [item["path"] for item in payload["groups"]["extra"]] == ["extra.bin"]
    progress_paths = {item["path"] for item in payload["progress"]}
    assert progress_paths == {"weights.bin", "wrong.bin"}
    assert all(item["percent"] == 100 for item in payload["progress"])
    assert seen
    encoded = json.dumps(payload)
    assert str(tmp_path) not in encoded
    assert "is safe" not in encoded.lower()
    assert payload["summary"]["size_only"] == 1
    assert payload["summary"]["ok"] == 2


def test_verify_refuses_a_token_in_the_body_and_keeps_env_token_off_the_url(tmp_path):
    _model_folder(tmp_path)
    roots = {"models": tmp_path / "models"}
    status, payload = handle_verify(
        {
            "root": "models",
            "path": "example",
            "repo": "example/model-name",
            "token": TOKEN,
        },
        roots,
        environ={},
    )
    assert status == 400
    assert TOKEN not in json.dumps(payload)

    captured = {}

    def transport(url, headers, _timeout):
        captured["url"] = url
        captured["authorization"] = headers.get("Authorization")
        body = json.dumps([{"type": "file", "path": "readme.txt", "size": 3}]).encode("utf-8")
        return 200, {"x-repo-commit": "b" * 40}, body

    status, payload = handle_verify(
        {"root": "models", "path": "example", "repo": "example/model-name"},
        roots,
        environ={"HF_TOKEN": TOKEN},
        transport=transport,
    )
    assert status == 200
    assert captured["authorization"] == f"Bearer {TOKEN}"
    assert TOKEN not in captured["url"]
    assert captured["url"].startswith("https://huggingface.co/")
    assert TOKEN not in json.dumps(payload)
    assert payload["groups"]["size_only"]


def test_share_serialization_summarizes_the_diff_and_needs(tmp_path):
    status, payload = handle_share({"workflow": _workflow()})
    assert status == 200
    assert payload["disclaimer"] == DISCLAIMER
    summary = payload["summary"]
    assert summary["changed"] is True
    assert summary["share"] is True
    assert summary["counts"]["geometry.rounded"] >= 1
    assert summary["counts"]["state.viewport"] == 1
    assert summary["counts"]["path.basename"] >= 1
    workflow = json.loads(payload["workflow"])
    assert [node["id"] for node in workflow["nodes"]] == [1, 2]
    assert "C:/models" not in payload["workflow"]
    assert "ds" not in workflow.get("extra", {})
    custom = payload["needs"]["custom_nodes"]
    assert custom == [{"class_type": "ExampleCustom", "node_id": "2"}]
    names = {item["name"] for item in payload["needs"]["files"]}
    assert names == {"model.safetensors"}
    encoded = json.dumps({"summary": summary, "needs": payload["needs"]})
    assert "C:/models" not in encoded
    assert str(tmp_path) not in encoded
    assert "is safe" not in encoded.lower()


def test_share_rejects_a_document_that_is_not_a_workflow():
    status, payload = handle_share({"workflow": {"hello": "example"}})
    assert status == 400
    assert "error" in payload
    assert "hello" not in payload["error"]
