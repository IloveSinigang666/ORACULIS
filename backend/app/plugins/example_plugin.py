"""Example ORACULIS plugin manifest (#161).

This file is discovered but not imported by the platform. To build a real
plugin, implement the referenced entrypoint and wire it into a module registry
once operator review is complete.
"""

PLUGIN = {
    "key": "example-enricher",
    "name": "Example Event Enricher",
    "version": "0.1.0",
    "phase": 6,
    "description": "Reference plugin manifest — demonstrates discovery without execution.",
    "entrypoint": "example_plugin:register",
}


def register() -> dict:
    """Placeholder plugin entrypoint."""
    return {"registered": True, "capabilities": ["event-enrichment"]}
