"""ComfyUI custom node: sidebar panel and local routes.

There are no graph nodes. NODE_CLASS_MAPPINGS stays empty on purpose.
The panel is registered from js/airlock.js through the frontend extension API.
"""

from __future__ import annotations

WEB_DIRECTORY = "./js"
NODE_CLASS_MAPPINGS: dict[str, type] = {}
NODE_DISPLAY_NAME_MAPPINGS: dict[str, str] = {}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]


def _register_routes() -> None:
    try:
        from server import PromptServer
    except Exception:
        return
    instance = getattr(PromptServer, "instance", None)
    routes = getattr(instance, "routes", None)
    if routes is None:
        return
    from comfy_airlock.routes import register

    register(routes)


_register_routes()
