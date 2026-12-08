# Contributing

Thanks for helping improve comfy-airlock. It is a sidebar in front of model-airlock, hf-verify, and comfy-workflow-tidy. Changes should keep the limits of those tools obvious.

## Setup

Python 3.10 or newer. From a checkout:

```bash
python -m pip install -e ".[dev]"
python -m pytest
```

Runtime dependencies stay empty. The three tools live under `vendor/` at the commits in `vendor/VENDOR.md`. Tests use pytest. Do not add a `git+` URL to `requirements.txt`. Do not add telemetry.

## Behaviour that should stay

- Never tell the user a folder, file, or workflow is safe to load. An empty scan leaves the risk unknown. Say that.
- Do not install, execute, import, or unpickle scanned code. A git URL is cloned into a temp directory and then scanned as data. Install scripts in that checkout are not run.
- Do not write outside a temporary directory. Do not accept a client path that resolves outside the ComfyUI `custom_nodes` and `models` roots, including through a symlink.
- Network stays limited to the hf-verify Hub file-list read and the optional git clone.
- `HF_TOKEN` comes from the server environment only. Do not accept it from the browser, do not put it in a URL, and do not include it in a response.
- The panel keeps model-airlock's disclaimer text.

## Vendored packages

Do not edit files under `vendor/` except when replacing a whole package with a newer upstream snapshot. When you do that, update the commit and version in `vendor/VENDOR.md` in the same change, and keep the upstream `LICENSE` file next to the package. The snapshot's tests are not copied; this repository tests the route logic that calls the public functions.

## Fixtures

Tests should build small synthetic files in a temporary directory.

- Do not add real malware, weaponized documents, or copies of untrusted downloads.
- A fixture may contain a line of Python that would write a marker file if it were imported. The test is there to show the import did not happen. Do not run that file.
- Keep examples, comments, commit messages, and docs generic. Do not add machine names, personal paths, real prompts, model lists, email addresses, or other personal details. The author name to use is Deconstruct.

## Pull requests

Include a test that fails before the change and passes after it when the change is in the Python route logic. Run `python -m pytest` before opening the pull request.

The sidebar needs ComfyUI frontend 1.2.4 or newer for `registerSidebarTab`. If you change that API use, update the README with the frontend version it requires.
