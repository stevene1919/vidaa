"""Architectural compliance tests enforcing unidirectional layering and shim parity."""

from __future__ import annotations

import ast
from pathlib import Path

INTEGRATION_DIR = Path(__file__).resolve().parent.parent / "custom_components" / "vidaa"

_FORBIDDEN_TV_TARGETS = frozenset(
    {
        "flow",
        "mqtt",
        "media_player",
        "sensor",
        "services",
        "triggers",
        "entity",
        "lifecycle",
        "lifecycle_hooks",
        "migration",
        "repairs",
        "diagnostics",
        "helpers",
        "binary_sensor",
        "button",
        "number",
        "remote",
        "select",
        "switch",
        "config_flow",
    }
)


def _iter_runtime_internal_imports(py_path: Path) -> list[tuple[int, str]]:
    """Return (lineno, target_top_module) for non-TYPE_CHECKING imports targeting integration modules."""
    tree = ast.parse(py_path.read_text(encoding="utf-8"))
    results: list[tuple[int, str]] = []

    def _visit(node: ast.AST) -> None:
        if isinstance(node, ast.If) and isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING":
            for stmt in node.orelse:
                _visit(stmt)
            return
        if isinstance(node, ast.ImportFrom):
            if node.level >= 2:
                if node.module:
                    results.append((node.lineno, node.module.split(".")[0]))
                else:
                    results.extend((node.lineno, alias.name.split(".")[0]) for alias in node.names)
            elif node.level == 0 and node.module:
                for prefix in ("custom_components.vidaa.", "custom_components.hisense_vidaa."):
                    if node.module.startswith(prefix):
                        target = node.module[len(prefix) :].split(".")[0]
                        results.append((node.lineno, target))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                for prefix in ("custom_components.vidaa.", "custom_components.hisense_vidaa."):
                    if alias.name.startswith(prefix):
                        target = alias.name[len(prefix) :].split(".")[0]
                        results.append((node.lineno, target))
        for child in ast.iter_child_nodes(node):
            _visit(child)

    _visit(tree)
    return results


def test_unidirectional_layering_compliance() -> None:
    """Layer 0 (protocol/) and Layer 1 (tv/) must never import upward layers at runtime."""
    protocol_violations: list[str] = []
    for py_path in sorted((INTEGRATION_DIR / "protocol").rglob("*.py")):
        for lineno, target in _iter_runtime_internal_imports(py_path):
            if target != "protocol" and not target.startswith("const"):
                rel = py_path.relative_to(INTEGRATION_DIR)
                protocol_violations.append(f"{rel}:{lineno} -> {target}")

    tv_violations: list[str] = []
    for py_path in sorted((INTEGRATION_DIR / "tv").rglob("*.py")):
        for lineno, target in _iter_runtime_internal_imports(py_path):
            if target in _FORBIDDEN_TV_TARGETS:
                rel = py_path.relative_to(INTEGRATION_DIR)
                tv_violations.append(f"{rel}:{lineno} -> {target}")

    assert not protocol_violations, f"Layer 0 protocol/ upward imports: {protocol_violations}"
    assert not tv_violations, f"Layer 1 tv/ upward imports: {tv_violations}"


def test_tv_fingerprint_compatibility_shims() -> None:
    """Backwards-compatible tv.* shims expose the identical canonical functions from protocol.*."""
    from custom_components.vidaa.protocol import (
        network_utils as proto_net,
        upnp_desc as proto_upnp_desc,
    )
    from custom_components.vidaa.tv import (
        fingerprint as tv_fp,
        upnp_desc as tv_upnp_desc,
    )

    assert tv_fp.get_arp_mac is proto_net.get_arp_mac
    assert tv_fp.format_drift_human is proto_net.format_drift_human
    assert tv_upnp_desc.parse_upnp_renderer_descriptor is proto_upnp_desc.parse_upnp_renderer_descriptor
    assert tv_fp.parse_upnp_description_properties is proto_upnp_desc.parse_upnp_description_properties
