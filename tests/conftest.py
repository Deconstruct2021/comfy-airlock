"""Make the vendored packages importable before test modules load their deps."""

from comfy_airlock.vendor_path import enable

enable()
