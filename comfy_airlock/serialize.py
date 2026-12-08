"""Turn tool results into JSON the sidebar can render.

Payloads include model-airlock's disclaimer. They do not include a safety
verdict, and scan targets are root ids or git URLs rather than absolute paths.
"""

from __future__ import annotations

import json
from typing import Any

from comfy_airlock import __version__
from comfy_workflow_tidy.needs import NeedsReport, render_needs
from comfy_workflow_tidy.report import render as render_tidy
from comfy_workflow_tidy.tidy import Report as TidyReport
from hf_verify.records import Report as VerifyReport
from hf_verify.report import to_json
from model_airlock.constants import DISCLAIMER
from model_airlock.findings import ScanResult
from model_airlock.report import result_payload

SCAN_NOTE_EMPTY = "No risk signals matched these checks. The risk is still unknown."
SCAN_NOTE_HITS = "Signals are grouped by severity. They are not a verdict."
VERIFY_NOTE = (
    "A match means the local files agree with the published list. "
    "Where the list has no sha256, the row is size-only. "
    "This is not a verdict about the files."
)
SHARE_NOTE = (
    "Share redaction is on. The summary does not include removed text. "
    "This does not check that the graph will run."
)

_SEVERITIES = ("high", "caution", "info")


def serialize_scan(result: ScanResult, *, label: str, source: str) -> dict[str, Any]:
    payload = result_payload(result)
    payload["extension"] = "comfy-airlock"
    payload["extension_version"] = __version__
    payload["target"] = label
    payload["source"] = source
    payload["disclaimer"] = DISCLAIMER
    findings = payload.get("findings")
    if not isinstance(findings, list):
        findings = []
    payload["groups"] = _group_findings(findings)
    payload["note"] = SCAN_NOTE_EMPTY if not findings else SCAN_NOTE_HITS
    return payload


def serialize_verify(report: VerifyReport, progress: list[dict[str, Any]]) -> dict[str, Any]:
    payload = to_json(report)
    payload["extension"] = "comfy-airlock"
    payload["extension_version"] = __version__
    payload["disclaimer"] = DISCLAIMER
    payload["note"] = VERIFY_NOTE
    payload["progress"] = progress
    payload["groups"] = _group_files(payload.get("files"))
    return payload


def serialize_share(tidy_report: TidyReport, needs_report: NeedsReport) -> dict[str, Any]:
    summary = json.loads(render_tidy(tidy_report, json_report=True))
    needs = json.loads(render_needs(needs_report, "json"))
    return {
        "extension": "comfy-airlock",
        "extension_version": __version__,
        "disclaimer": DISCLAIMER,
        "note": SHARE_NOTE,
        "summary": summary,
        "needs": needs,
        "workflow": tidy_report.text,
    }


def compact_progress(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep the latest progress event for each relative path."""

    latest: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for event in events:
        path = event.get("path")
        if not isinstance(path, str):
            continue
        if path not in latest:
            order.append(path)
        latest[path] = event
    return [latest[path] for path in order]


def _group_findings(findings: list[Any]) -> dict[str, list[Any]]:
    groups: dict[str, list[Any]] = {name: [] for name in _SEVERITIES}
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        severity = finding.get("severity")
        if severity in groups:
            groups[severity].append(finding)
    return groups


def _group_files(files: object) -> dict[str, list[Any]]:
    groups: dict[str, list[Any]] = {
        "ok": [],
        "size_only": [],
        "missing": [],
        "mismatch": [],
        "extra": [],
        "unreadable": [],
    }
    if not isinstance(files, list):
        return groups
    for item in files:
        if not isinstance(item, dict):
            continue
        status = item.get("status")
        check = item.get("check")
        if status == "ok" and check == "size-only":
            groups["size_only"].append(item)
        elif status == "ok":
            groups["ok"].append(item)
        elif status == "missing":
            groups["missing"].append(item)
        elif status in {"size-mismatch", "hash-mismatch"}:
            groups["mismatch"].append(item)
        elif status == "extra":
            groups["extra"].append(item)
        elif status == "unreadable":
            groups["unreadable"].append(item)
    return groups
