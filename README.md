# comfy-airlock

comfy-airlock is a ComfyUI extension. It adds a sidebar panel and a few routes on ComfyUI's own server. The panel runs three existing tools:

- [model-airlock](https://github.com/Deconstruct2021/model-airlock) reports risk signals in a model folder or a custom-node folder.
- [hf-verify](https://github.com/Deconstruct2021/hf-verify) checks that files in a folder match a Hugging Face repo's published sizes and sha256 values, or a saved manifest.
- [comfy-workflow-tidy](https://github.com/Deconstruct2021/comfy-workflow-tidy) tidies the workflow on the canvas for sharing and lists the custom nodes and model files it names.

Version 0.1.0. Python 3.10 or newer.

## Disclaimer

This is the same disclaimer model-airlock prints. The panel shows it on every view, and every JSON response includes it.

> This scan is a heuristic aid and not a security guarantee. model-airlock does not run the files it inspects, and it reports risk signals only. An empty report leaves the risk unknown, because these checks can miss things.

comfy-airlock never tells you a folder, a download, or a workflow is safe to load. A verify match means the bytes agree with the list you compared them to. A tidy workflow is only a cleaned copy.

## What it does not do

- It does not install custom nodes or models.
- It does not execute, import, or unpickle the files it scans.
- It does not download model weights. hf-verify only reads the Hub file list (paths, sizes, and LFS sha256).
- It does not write outside a temporary directory. The git clone and an uploaded manifest live there and are deleted when the request finishes. The cleaned workflow is returned to the browser; it is not saved on the server.
- It does not send `HF_TOKEN` to the browser. The token is read from the server environment, and only hf-verify sends it, as an `Authorization` header to `https://huggingface.co`. A token in the request body is rejected.

Network use is limited to that Hub read and to the optional git clone.

## Install

Copy this repository into ComfyUI's `custom_nodes` directory:

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/Deconstruct2021/comfy-airlock.git
```

Restart ComfyUI. There are no runtime pip packages. `requirements.txt` is comments only, so the ComfyUI manager does not install anything for this node. Do not add `git+` URLs to it.

The optional "scan a git URL" action needs the `git` executable on `PATH`. Folder scans, verify, and share-clean do not.

### Frontend version

The panel uses the ComfyUI frontend extension API: `app.registerExtension` and `app.extensionManager.registerSidebarTab`. That sidebar call was added in **ComfyUI frontend 1.2.4**. Older frontends still load the extension file, and the script logs a warning instead of registering a tab.

The JavaScript imports `../../scripts/app.js` and `../../scripts/api.js`, which is the path the frontend serves for extensions under `WEB_DIRECTORY`.

There is no graph node. `NODE_CLASS_MAPPINGS` is empty.

## The panel

The sidebar icon is a plain shield outline. The title is Airlock. The disclaimer sits at the top. Three buttons switch the page: Scan, Verify, and Share.

**Scan.** A menu lists the `custom_nodes` and `models` roots ComfyUI is using. Under that is the folder you are in, an Up button, and the subfolders of that directory. "Scan this folder" runs model-airlock and groups the findings into High, Caution, and Info. Each row shows the rule id, the path, the line when there is one, and the summary.

Below that, a text field takes an `https` git URL. "Scan git URL" clones it with `git clone --depth 1` into a temporary directory, scans the checkout, and deletes the directory. Submodules are not fetched, hooks are pointed at an empty directory, and install scripts in the checkout are not run. The findings use the URL as the target name, not the temporary path.

**Verify.** The same kind of folder picker, plus a repo id (for example `example/model-name`), an optional revision (default `main`), or a manifest file from your computer. You pass one of those, not both. While hashes run, the status line shows the file name and percent. The result groups rows into OK, Size only, Missing, Mismatch, Extra, and Unreadable. Size only means the list had a size and no sha256.

**Share.** "Tidy current workflow" reads the graph that is open on the canvas (`app.graphToPrompt()`, or `app.graph.serialize()` if that is all the frontend offers). Share redaction is on: emails, credential-shaped strings, URL userinfo, and embedded blobs are removed from the copy, and absolute paths become file names. The page lists what changed, without printing the removed text, then lists custom node classes and file names the workflow references. "Download cleaned JSON" saves that copy in the browser.

This repository has no screenshots. The description above is the panel.

## Routes

All of these are on ComfyUI's server, the same process as the other PromptServer routes.

| Method | Path | Body or query |
| --- | --- | --- |
| GET | `/comfy-airlock/roots` | none |
| GET | `/comfy-airlock/list` | `root`, `path` |
| POST | `/comfy-airlock/scan` | `{root, path}` or `{git_url}` |
| POST | `/comfy-airlock/verify` | `{root, path, repo?, revision?, manifest?}` |
| POST | `/comfy-airlock/share` | `{workflow}` |

The panel calls these through `api.fetchApi`. That helper prefixes `/api`, and ComfyUI mirrors routes registered at startup under `/api` as well, so the browser request is `/api/comfy-airlock/roots` and the same handler is also mounted at `/comfy-airlock/roots`.

`root` is an id such as `models` or `custom_nodes`, not a filesystem path. `path` is relative to that root. The server rejects absolute paths, parent segments (`..`), and any path whose resolved real path, including through a symlink, leaves the root. Responses do not include absolute paths.

Verify answers with newline-delimited JSON: `progress` events, then either `result` or `error`. The other routes return one JSON object.

A second `custom_nodes` or `models` directory configured in ComfyUI is exposed as `custom_nodes-2` or `models-2`. Model folders that ComfyUI adds outside `models_dir` (extra model paths that are not under that directory) are not in the picker.

## Dependencies

The three tools are copied into `vendor/` at the commits in [vendor/VENDOR.md](vendor/VENDOR.md). Each copy includes its MIT licence. comfy-airlock calls their public Python functions (`scan_path`, `fetch_listing`, `compare_files`, `load_manifest`, `tidy_text`, `needs_text`, and the report helpers). It does not reimplement the checks.

Vendoring is the install path because a `git+` line in `requirements.txt` is one of the signals model-airlock reports, and these packages are not required from PyPI for this extension. Updating a tool means replacing the copied package and the commit recorded in `vendor/VENDOR.md`.

## Publishing

`pyproject.toml` has a `[tool.comfy]` section:

```toml
[tool.comfy]
PublisherId = "deconstruct"
DisplayName = "comfy-airlock"
```

The publisher id `deconstruct` has to exist on the Comfy Registry before this node can be published. Creating that publisher is a step on the registry site. This repository does not create it.

The sidebar API requirement (frontend 1.2.4 or newer) is documented here. It is not pinned as a pip dependency, because installing `comfyui-frontend-package` from this custom node would be the wrong place to change the frontend ComfyUI is already running.

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest
```

Tests cover path containment and result serialisation. They do not import ComfyUI. Continuous integration runs them on Ubuntu, Windows, and macOS, on Python 3.10 and 3.12.

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

MIT. Copyright (c) 2026 Deconstruct. See [LICENSE](LICENSE).

The vendored packages are also MIT, Copyright (c) 2026 Deconstruct. Their licence files are in `vendor/model_airlock/LICENSE`, `vendor/hf_verify/LICENSE`, and `vendor/comfy_workflow_tidy/LICENSE`.
