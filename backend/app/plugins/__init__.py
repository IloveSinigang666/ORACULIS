"""Plugin registry (#161).

Plugins live in `backend/app/plugins/` as Python modules exposing a top-level
``PLUGIN = {...}`` manifest. The admin API lists them **without importing**
plugin code (AST parsing only), so merely dropping a file on disk cannot execute
it. Enabling plugins is an explicit deployment decision.
"""

from __future__ import annotations

import ast
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent


def discover_plugins() -> list[dict]:
    plugins: list[dict] = []
    for path in sorted(PLUGIN_DIR.glob("*.py")):
        if path.name.startswith("_"):
            continue
        manifest: dict = {}
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
                    if "PLUGIN" in targets:
                        manifest = ast.literal_eval(node.value)
                        break
        except (OSError, SyntaxError, ValueError):
            manifest = {}
        plugins.append(
            {
                "file": path.name,
                "key": manifest.get("key", path.stem),
                "name": manifest.get("name", path.stem.replace("_", " ").title()),
                "version": manifest.get("version", "0.0.0"),
                "description": manifest.get("description", ""),
                "phase": manifest.get("phase"),
                "entrypoint": manifest.get("entrypoint"),
                "enabled": False,
                "loaded": False,
            }
        )
    return plugins
