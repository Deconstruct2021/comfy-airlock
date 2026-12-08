import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const DISCLAIMER = "This scan is a heuristic aid and not a security guarantee. model-airlock does not run the files it inspects, and it reports risk signals only. An empty report leaves the risk unknown, because these checks can miss things.";

const SEVERITY_LABELS = [
  ["high", "High"],
  ["caution", "Caution"],
  ["info", "Info"],
];

const VERIFY_LABELS = [
  ["ok", "OK"],
  ["size_only", "Size only"],
  ["missing", "Missing"],
  ["mismatch", "Mismatch"],
  ["extra", "Extra"],
  ["unreadable", "Unreadable"],
];

app.registerExtension({
  name: "comfy-airlock.sidebar",
  async setup() {
    ensureCss();
    const manager = app.extensionManager;
    if (!manager || typeof manager.registerSidebarTab !== "function") {
      console.warn(
        "comfy-airlock: this frontend has no sidebar tab API. ComfyUI frontend 1.2.4 or newer is required."
      );
      return;
    }
    const panel = createPanel();
    manager.registerSidebarTab({
      id: "comfy-airlock",
      icon: "comfy-airlock-icon",
      title: "Airlock",
      tooltip: "Scan folders, verify model files, tidy a workflow for sharing",
      type: "custom",
      render(element) {
        element.replaceChildren(panel.element);
      },
      destroy() {
        panel.abort();
      },
    });
  },
});

function ensureCss() {
  const href = new URL("./airlock.css", import.meta.url).href;
  if (document.querySelector("link[data-comfy-airlock-css]")) {
    return;
  }
  const link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = href;
  link.dataset.comfyAirlockCss = "1";
  document.head.append(link);
}

function createPanel() {
  let controller = new AbortController();
  const root = el("div", "comfy-airlock");
  const disclaimer = el("p", "disclaimer");
  disclaimer.textContent = DISCLAIMER;
  const tabs = el("div", "tabs");
  const pages = {
    scan: el("section"),
    verify: el("section"),
    share: el("section"),
  };
  const buttons = {};
  for (const [id, label] of [
    ["scan", "Scan"],
    ["verify", "Verify"],
    ["share", "Share"],
  ]) {
    const button = el("button");
    button.type = "button";
    button.textContent = label;
    button.addEventListener("click", () => show(id));
    buttons[id] = button;
    tabs.append(button);
  }
  root.append(disclaimer, tabs, pages.scan, pages.verify, pages.share);

  const scanPicker = folderPicker();
  const verifyPicker = folderPicker();
  pages.scan.append(scanSection(scanPicker, () => controller.signal));
  pages.verify.append(verifySection(verifyPicker, () => controller.signal));
  pages.share.append(shareSection(() => controller.signal));
  show("scan");

  function show(id) {
    for (const key of Object.keys(pages)) {
      pages[key].hidden = key !== id;
      buttons[key].setAttribute("aria-selected", key === id ? "true" : "false");
    }
  }

  return {
    element: root,
    abort() {
      controller.abort();
      controller = new AbortController();
    },
  };
}

function scanSection(picker, signal) {
  const section = el("div");
  const help = el("p", "help");
  help.textContent =
    "Pick a folder under custom_nodes or models. The optional git URL is cloned into a temporary folder, scanned, and deleted. No install script is run, and the cloned code is not imported.";
  const gitLabel = el("label");
  gitLabel.textContent = "Git URL (optional)";
  const gitUrl = el("input");
  gitUrl.type = "text";
  gitUrl.spellcheck = false;
  gitUrl.placeholder = "https://example.com/org/custom-node.git";
  gitUrl.autocomplete = "off";
  const actions = el("div", "row");
  const scanFolderButton = el("button");
  scanFolderButton.type = "button";
  scanFolderButton.textContent = "Scan this folder";
  const scanGitButton = el("button");
  scanGitButton.type = "button";
  scanGitButton.textContent = "Scan git URL";
  actions.append(scanFolderButton, scanGitButton);
  const output = resultBox();
  scanFolderButton.addEventListener("click", () => {
    const selection = picker.selection();
    run(output, [scanFolderButton, scanGitButton], () =>
      postJson("/comfy-airlock/scan", { root: selection.root, path: selection.path }, signal())
    ).then((payload) => {
      if (payload) renderScan(output.body, payload);
    });
  });
  scanGitButton.addEventListener("click", () => {
    const url = gitUrl.value.trim();
    if (!url) {
      output.showError("Enter an https git URL, or scan a folder.");
      return;
    }
    run(output, [scanFolderButton, scanGitButton], () =>
      postJson("/comfy-airlock/scan", { git_url: url }, signal())
    ).then((payload) => {
      if (payload) renderScan(output.body, payload);
    });
  });
  section.append(help, picker.element, actions, gitLabel, gitUrl, output.element);
  return section;
}

function verifySection(picker, signal) {
  const section = el("div");
  const help = el("p", "help");
  help.textContent =
    "Check a model folder against a Hugging Face repo id, or against a manifest file. The Hub request reads the file list only. HF_TOKEN is taken from the server environment and is not sent to this page.";
  const repoLabel = el("label");
  repoLabel.textContent = "Repo id";
  const repo = el("input");
  repo.type = "text";
  repo.spellcheck = false;
  repo.placeholder = "example/model-name";
  repo.autocomplete = "off";
  const revisionLabel = el("label");
  revisionLabel.textContent = "Revision";
  const revision = el("input");
  revision.type = "text";
  revision.spellcheck = false;
  revision.placeholder = "main";
  revision.autocomplete = "off";
  const manifestLabel = el("label");
  manifestLabel.textContent = "Manifest file";
  const manifest = el("input");
  manifest.type = "file";
  manifest.accept = "application/json,.json";
  const button = el("button");
  button.type = "button";
  button.textContent = "Verify folder";
  const output = resultBox();
  button.addEventListener("click", async () => {
    const selection = picker.selection();
    const body = { root: selection.root, path: selection.path };
    const repoId = repo.value.trim();
    const rev = revision.value.trim();
    const file = manifest.files && manifest.files[0];
    if (repoId && file) {
      output.showError("Pass either a repo id or a manifest, not both.");
      return;
    }
    if (!repoId && !file) {
      output.showError("Enter a repo id or choose a manifest file.");
      return;
    }
    if (repoId) {
      body.repo = repoId;
      if (rev) body.revision = rev;
    } else {
      body.manifest = await file.text();
    }
    output.clear();
    output.showStatus("Verifying…");
    button.disabled = true;
    try {
      const payload = await postVerify("/comfy-airlock/verify", body, signal(), (event) => {
        const percent = Number(event.percent);
        const path = typeof event.path === "string" ? event.path : "";
        output.showStatus(`Hashing ${path} ${percent}%`);
      });
      renderVerify(output.body, payload);
      output.showStatus("");
    } catch (error) {
      if (error && error.name === "AbortError") return;
      output.showError(errorMessage(error));
    } finally {
      button.disabled = false;
    }
  });
  section.append(
    help,
    picker.element,
    repoLabel,
    repo,
    revisionLabel,
    revision,
    manifestLabel,
    manifest,
    button,
    output.element
  );
  return section;
}

function shareSection(signal) {
  const section = el("div");
  const help = el("p", "help");
  help.textContent =
    "Tidy the workflow open on the canvas and list the custom nodes and model files it names. Share redaction is on. The summary does not include removed text. Nothing is written on the server.";
  const button = el("button");
  button.type = "button";
  button.textContent = "Tidy current workflow";
  const output = resultBox();
  button.addEventListener("click", async () => {
    output.clear();
    button.disabled = true;
    try {
      const workflow = await currentWorkflow();
      output.showStatus("Tidying…");
      const payload = await postJson("/comfy-airlock/share", { workflow }, signal());
      renderShare(output.body, payload);
      output.showStatus("");
    } catch (error) {
      if (error && error.name === "AbortError") return;
      output.showError(errorMessage(error));
    } finally {
      button.disabled = false;
    }
  });
  section.append(help, button, output.element);
  return section;
}

function folderPicker() {
  const box = el("div");
  const rootSelect = el("select");
  const pathLine = el("div", "path");
  const up = el("button");
  up.type = "button";
  up.textContent = "Up";
  const dirs = el("div", "dirs");
  const row = el("div", "row");
  row.append(rootSelect, up);
  box.append(row, pathLine, dirs);
  let roots = [];
  let rootId = "";
  let path = "";
  let generation = 0;

  rootSelect.addEventListener("change", () => {
    rootId = rootSelect.value;
    path = "";
    refresh();
  });
  up.addEventListener("click", () => {
    const parts = path.split("/").filter(Boolean);
    parts.pop();
    path = parts.join("/");
    refresh();
  });

  loadRoots()
    .then((payload) => {
      roots = Array.isArray(payload.roots) ? payload.roots : [];
      rootSelect.replaceChildren();
      if (!roots.length) {
        pathLine.textContent = payload.note || "No folders are available.";
        up.disabled = true;
        return;
      }
      for (const item of roots) {
        const option = document.createElement("option");
        option.value = item.id;
        option.textContent = item.label || item.id;
        rootSelect.append(option);
      }
      rootId = roots[0].id;
      refresh();
    })
    .catch((error) => {
      pathLine.textContent = errorMessage(error);
    });

  function refresh() {
    const ticket = ++generation;
    up.disabled = !path;
    pathLine.textContent = path ? `${rootId}/${path}` : rootId || "";
    dirs.replaceChildren();
    if (!rootId) return;
    const query = new URLSearchParams({ root: rootId, path });
    getJson(`/comfy-airlock/list?${query.toString()}`)
      .then((payload) => {
        if (ticket !== generation) return;
        path = typeof payload.path === "string" ? payload.path : path;
        pathLine.textContent = path ? `${payload.root}/${path}` : String(payload.root || rootId);
        up.disabled = !path;
        dirs.replaceChildren();
        const directories = Array.isArray(payload.directories) ? payload.directories : [];
        if (!directories.length) {
          const empty = el("p", "help");
          empty.textContent = "No subfolders.";
          dirs.append(empty);
        }
        for (const directory of directories) {
          const button = el("button");
          button.type = "button";
          button.textContent = directory.name;
          button.addEventListener("click", () => {
            path = directory.path;
            refresh();
          });
          dirs.append(button);
        }
        if (payload.truncated) {
          const note = el("p", "help");
          note.textContent = "The list was cut off. Narrow the folder.";
          dirs.append(note);
        }
      })
      .catch((error) => {
        if (ticket !== generation) return;
        pathLine.textContent = errorMessage(error);
      });
  }

  return {
    element: box,
    selection() {
      return { root: rootId, path };
    },
  };
}

function resultBox() {
  const box = el("div");
  const status = el("p", "status");
  const error = el("p", "error");
  error.setAttribute("role", "alert");
  const body = el("div");
  box.append(status, error, body);
  return {
    element: box,
    body,
    clear() {
      status.textContent = "";
      error.textContent = "";
      body.replaceChildren();
    },
    showStatus(text) {
      status.textContent = text || "";
      if (text) error.textContent = "";
    },
    showError(text) {
      status.textContent = "";
      error.textContent = text || "Request failed.";
    },
  };
}

async function run(output, buttons, action) {
  output.clear();
  output.showStatus("Working…");
  for (const button of buttons) button.disabled = true;
  try {
    const payload = await action();
    output.showStatus("");
    return payload;
  } catch (error) {
    if (error && error.name === "AbortError") return null;
    output.showError(errorMessage(error));
    return null;
  } finally {
    for (const button of buttons) button.disabled = false;
  }
}

function renderScan(body, payload) {
  body.replaceChildren();
  const note = el("p");
  note.textContent = textOf(payload.note);
  const meta = el("p");
  const highest = payload.highest_severity || "none";
  const counts = payload.counts || {};
  meta.textContent =
    `Target: ${textOf(payload.target)}  Source: ${textOf(payload.source)}  ` +
    `Files considered: ${payload.file_count ?? 0}  ` +
    `Highest signal: ${highest}  ` +
    `${counts.high || 0} high, ${counts.caution || 0} caution, ${counts.info || 0} info`;
  body.append(note, meta);
  const groups = payload.groups || {};
  for (const [key, label] of SEVERITY_LABELS) {
    const items = Array.isArray(groups[key]) ? groups[key] : [];
    if (!items.length) continue;
    const group = el("div", "group");
    const heading = el("h3", key);
    heading.textContent = `${label} (${items.length})`;
    group.append(heading);
    for (const finding of items) {
      const block = el("div", "finding");
      const where = el("div", "where");
      const location = finding.line ? `${finding.path}:${finding.line}` : finding.path;
      where.textContent = `[${textOf(finding.rule)}] ${textOf(location)}`;
      const summary = el("div");
      summary.textContent = textOf(finding.summary);
      block.append(where, summary);
      if (finding.detail) {
        const detail = el("div");
        detail.textContent = textOf(finding.detail);
        block.append(detail);
      }
      group.append(block);
    }
    body.append(group);
  }
}

function renderVerify(body, payload) {
  body.replaceChildren();
  const note = el("p");
  note.textContent = textOf(payload.note);
  const summary = payload.summary || {};
  const meta = el("p");
  meta.textContent =
    `Repo: ${textOf(payload.repo_id)}  Revision: ${textOf(payload.revision)}  ` +
    `Source: ${textOf(payload.source)}  Result: ${textOf(payload.result)}  ` +
    `OK: ${summary.ok || 0} (${summary.size_only || 0} size-only)  ` +
    `Missing: ${summary.missing || 0}  Mismatch: ${(summary.size_mismatch || 0) + (summary.hash_mismatch || 0)}  ` +
    `Extra: ${summary.extra || 0}  Unreadable: ${summary.unreadable || 0}`;
  body.append(note, meta);
  const progress = Array.isArray(payload.progress) ? payload.progress : [];
  if (progress.length) {
    const progressLine = el("p", "help");
    progressLine.textContent = progress
      .map((event) => `${textOf(event.path)} ${event.percent}%`)
      .join("  ");
    body.append(progressLine);
  }
  const groups = payload.groups || {};
  for (const [key, label] of VERIFY_LABELS) {
    const items = Array.isArray(groups[key]) ? groups[key] : [];
    if (!items.length) continue;
    const group = el("div", "group");
    const heading = el("h3", key);
    heading.textContent = `${label} (${items.length})`;
    group.append(heading);
    for (const item of items) {
      const block = el("div", "file");
      const where = el("div", "where");
      where.textContent = textOf(item.path);
      const detail = el("div");
      detail.textContent = textOf(item.detail || item.status);
      block.append(where, detail);
      group.append(block);
    }
    body.append(group);
  }
}

function renderShare(body, payload) {
  body.replaceChildren();
  const note = el("p");
  note.textContent = textOf(payload.note);
  body.append(note);
  const summary = payload.summary || {};
  const counts = summary.counts || {};
  const changed = summary.changed ? "yes" : "no";
  const meta = el("p");
  meta.textContent = `Format: ${textOf(summary.format)}  Changed: ${changed}`;
  body.append(meta);
  const labels = {
    "geometry.rounded": "Positions rounded",
    "link.orphan": "Orphan links removed",
    "link.dangling": "Dangling link ids cleared",
    "state.viewport": "Viewport state removed",
    "path.basename": "Paths reduced to a file name",
    "share.email": "Emails redacted",
    "share.credential": "Credentials redacted",
    "share.url-userinfo": "URL userinfo redacted",
    "share.blob": "Embedded blobs redacted",
  };
  const findings = Array.isArray(summary.findings) ? summary.findings : [];
  const byKind = new Map();
  for (const finding of findings) {
    const kind = finding.kind || "other";
    if (!byKind.has(kind)) byKind.set(kind, []);
    byKind.get(kind).push(finding.path);
  }
  for (const [kind, paths] of byKind) {
    const group = el("div", "group");
    const heading = el("h3");
    heading.textContent = `${labels[kind] || kind}: ${counts[kind] || paths.length}`;
    group.append(heading);
    for (const item of paths) {
      const line = el("div", "where");
      line.textContent = textOf(item);
      group.append(line);
    }
    body.append(group);
  }
  if (!findings.length) {
    const none = el("p");
    none.textContent = "The tidy pass found nothing to change.";
    body.append(none);
  }
  const needs = payload.needs || {};
  const needsBox = el("div", "needs");
  const needsHeading = el("h3");
  const customNodes = Array.isArray(needs.custom_nodes) ? needs.custom_nodes : [];
  const files = Array.isArray(needs.files) ? needs.files : [];
  needsHeading.textContent = `Needs: ${customNodes.length} custom node class(es), ${files.length} file reference(s)`;
  needsBox.append(needsHeading);
  for (const node of customNodes) {
    const line = el("div");
    line.textContent = `Custom node ${textOf(node.class_type)} (node ${textOf(node.node_id)})`;
    needsBox.append(line);
  }
  for (const file of files) {
    const line = el("div");
    line.textContent = `${textOf(file.kind)} ${textOf(file.name)} (node ${textOf(file.node_id)}, ${textOf(file.field)})`;
    needsBox.append(line);
  }
  body.append(needsBox);
  if (typeof payload.workflow === "string") {
    const download = el("button");
    download.type = "button";
    download.textContent = "Download cleaned JSON";
    download.addEventListener("click", () => downloadJson("workflow.tidy.json", payload.workflow));
    body.append(download);
  }
}

async function currentWorkflow() {
  if (typeof app.graphToPrompt === "function") {
    const result = await app.graphToPrompt();
    if (result && result.workflow && typeof result.workflow === "object") {
      return result.workflow;
    }
  }
  if (app.graph && typeof app.graph.serialize === "function") {
    const workflow = app.graph.serialize();
    if (workflow && typeof workflow === "object") return workflow;
  }
  throw new Error("No workflow is open on the canvas.");
}

let rootsPromise = null;

function loadRoots() {
  if (!rootsPromise) {
    rootsPromise = getJson("/comfy-airlock/roots");
  }
  return rootsPromise;
}

async function getJson(path) {
  const response = await request(path, { method: "GET" });
  return readJsonResponse(response);
}

async function postJson(path, body, abortSignal) {
  const response = await request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: abortSignal,
  });
  return readJsonResponse(response);
}

async function postVerify(path, body, abortSignal, onProgress) {
  const response = await request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: abortSignal,
  });
  const type = response.headers.get("content-type") || "";
  if (!response.ok && !type.includes("ndjson")) {
    return readJsonResponse(response);
  }
  if (!type.includes("ndjson")) {
    return readJsonResponse(response);
  }
  if (!response.body || typeof response.body.getReader !== "function") {
    throw new Error("This browser could not read verify progress.");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result = null;
  while (true) {
    const chunk = await reader.read();
    if (chunk.done) break;
    buffer += decoder.decode(chunk.value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() || "";
    for (const line of lines) {
      if (!line.trim()) continue;
      const event = JSON.parse(line);
      if (event.event === "progress") onProgress(event);
      else if (event.event === "result") result = event.result;
      else if (event.event === "error") throw new Error(event.error || "verify failed");
    }
  }
  if (!result) throw new Error("verify returned no result");
  return result;
}

async function readJsonResponse(response) {
  let payload = null;
  try {
    payload = await response.json();
  } catch (_error) {
    payload = null;
  }
  if (!response.ok) {
    const message = payload && payload.error ? payload.error : `request failed (${response.status})`;
    throw new Error(message);
  }
  if (!payload || typeof payload !== "object") {
    throw new Error("response was not JSON");
  }
  return payload;
}

function request(path, options) {
  if (api && typeof api.fetchApi === "function") {
    return api.fetchApi(path, options);
  }
  return fetch(path, options);
}

function downloadJson(filename, text) {
  const blob = new Blob([text], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function errorMessage(error) {
  if (error && typeof error.message === "string" && error.message) return error.message;
  return "Request failed.";
}

function textOf(value) {
  if (value === null || value === undefined) return "";
  return String(value);
}

function el(tag, className) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  return node;
}
