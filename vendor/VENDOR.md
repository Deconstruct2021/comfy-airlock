# Vendored tools

comfy-airlock vendors the Python packages below instead of installing them from git. A `git+` requirement is itself one of the risk signals model-airlock reports, and this extension has to install with the file set in the repository.

The copies are unmodified snapshots of the upstream packages, including their MIT licence text. Each package directory contains that `LICENSE` file. Copyright (c) 2026 Deconstruct.

| Package | Version | Commit | Upstream |
| --- | --- | --- | --- |
| model-airlock | 0.1.0 | `3acc67a14357f0472c06033446614ae59834b7ec` | https://github.com/Deconstruct2021/model-airlock |
| hf-verify | 0.1.0 | `f43a90b95a5a2608c6031303ffb7ef6e43b9d1bb` | https://github.com/Deconstruct2021/hf-verify |
| comfy-workflow-tidy | 0.1.0 | `a358c70c41dfae017dd86a5db54e215dd9a3db69` | https://github.com/Deconstruct2021/comfy-workflow-tidy |

comfy-airlock calls the public functions in those packages. It does not reimplement the scanners. When a snapshot is updated, change the commit in this table in the same change as the copied files.
