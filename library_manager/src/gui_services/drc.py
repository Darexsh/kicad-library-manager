"""Active-project DRC rules and layer-count template services."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from sexpdata import Symbol, loads

from .settings import logger

try:
    from .. import library_manager as _library_manager
except ImportError:
    import library_manager as _library_manager

PROJECT_DIR = _library_manager.PROJECT_DIR

def get_project_drc_rules_path() -> Path:
    """Return the active project's DRC rules file, or its expected path."""
    project_dir = Path(PROJECT_DIR).resolve()
    project_files = sorted(project_dir.glob("*.kicad_pro"))

    if project_files:
        named_rules = project_files[0].with_suffix(".kicad_dru")
        if named_rules.exists():
            return named_rules

    fallback = project_dir / "Project.kicad_dru"
    if fallback.exists():
        return fallback

    existing_rules = sorted(project_dir.glob("*.kicad_dru"))
    if existing_rules:
        return existing_rules[0]

    if project_files:
        return project_files[0].with_suffix(".kicad_dru")
    return fallback


def update_drc_rules() -> bool:
    """
    Auto-select correct .kicad_dru template based on copper layer count
    and copy it to the active project's DRC rules file.
    """
    try:
        cwd = Path.cwd()
        layer_count = detect_drc_layer_count()
        if layer_count is None:
            return False
        logger.info(f"Detected {layer_count} copper layers.")

        dru_template_dir = None
        module_dir = Path(__file__).resolve().parent
        preferred_roots = [module_dir.parent, module_dir.parent.parent]
        for parent in preferred_roots + [cwd] + list(cwd.parents):
            cand = parent / "dru_templates"
            if cand.exists() and cand.is_dir():
                dru_template_dir = cand
                break
        if not dru_template_dir:
            logger.error("[ERROR] No 'dru_templates' folder found.")
            logger.error("[INFO] Ensure dru_templates is bundled with the plugin package or present near the project.")
            return False

        src = next(
            (fp for fp in dru_template_dir.glob(f"dru_{layer_count}_layer.kicad_dru")),
            None,
        )
        if not src or not src.exists():
            logger.error(f"[ERROR] No template found for {layer_count} layers.")
            return False

        dst = get_project_drc_rules_path()

        shutil.copyfile(src, dst)
        logger.info(f"Applied {src.name} -> {dst.name}")
        logger.info("[SUCCESS] DRC updated successfully.")
        return True

    except Exception as e:
        logger.error(f"[FAIL] DRC update failed: {e}")
        return False


def detect_drc_layer_count() -> int | None:
    """Detect copper layer count from the nearest project PCB file."""
    try:
        cwd = Path.cwd()
        pcb = None
        for parent in [cwd] + list(cwd.parents):
            hits = list(parent.glob("*.kicad_pcb"))
            if hits:
                pcb = hits[0]
                break
        if not pcb:
            logger.error("[ERROR] No .kicad_pcb file found.")
            return None
        logger.info(f"Found PCB file: {pcb.name}")

        with pcb.open("r", encoding="utf-8") as f:
            sexpr = loads(f.read())

        layers_block = None
        for e in sexpr:
            if isinstance(e, list) and e and e[0] == Symbol("layers"):
                layers_block = e
                break
        if not layers_block:
            logger.error("[ERROR] No (layers ...) block found in PCB file.")
            return None

        copper_layers = [
            layer
            for layer in layers_block[1:]
            if isinstance(layer, list)
            and len(layer) > 1
            and str(layer[1]).endswith(".Cu")
        ]
        return len(copper_layers)
    except Exception as e:
        logger.error(f"[ERROR] Failed to detect copper layer count: {e}")
        return None


# =========================
# Folder helpers
# =========================

__all__ = [name for name in globals() if not name.startswith("__")]
