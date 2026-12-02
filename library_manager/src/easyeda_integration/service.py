"""Project-aware EasyEDA component import workflow."""

import json
import shutil
from pathlib import Path

try:
    from .. import library_manager as _library_manager
except ImportError:
    import library_manager as _library_manager

from .api import EasyedaClient
from .converter import (
    _safe_name,
    append_symbol,
    build_footprint,
    build_symbol,
    ensure_symbol_available,
    obj_to_vrml,
    write_footprint,
)


PROJECT_DIR = _library_manager.PROJECT_DIR
PROJECT_SYMBOL_LIB = _library_manager.PROJECT_SYMBOL_LIB
PROJECT_FOOTPRINT_LIB = _library_manager.PROJECT_FOOTPRINT_LIB
PROJECT_FOOTPRINT_LIB_NAME = _library_manager.PROJECT_FOOTPRINT_LIB_NAME
PROJECT_3D_DIR = _library_manager.PROJECT_3D_DIR
INPUT_ZIP_FOLDER = _library_manager.INPUT_ZIP_FOLDER


def _find_3d_metadata(component: dict) -> dict | None:
    package_data = (component.get("packageDetail") or {}).get("dataStr") or {}
    for shape in package_data.get("shape", []):
        if isinstance(shape, dict):
            kind = str(shape.get("type") or shape.get("shapeType") or "").upper()
            raw = shape.get("data") or shape.get("attrs")
        else:
            parts = str(shape).split("~", 2)
            kind = parts[0].upper() if parts else ""
            raw = parts[1] if len(parts) > 1 else ""
        if kind != "SVGNODE":
            continue
        if isinstance(raw, str):
            try:
                node = json.loads(raw)
            except json.JSONDecodeError:
                continue
        elif isinstance(raw, dict):
            node = raw
        else:
            continue
        if not isinstance(node, dict):
            continue
        attrs = node.get("attrs") or node
        model_id = attrs.get("uuid") or attrs.get("modelUuid")
        if not model_id:
            continue
        origin = str(attrs.get("c_origin") or "0,0").split(",")
        rotation = str(attrs.get("c_rotation") or "0,0,0").split(",")
        head = package_data.get("head") or {}
        ox = float(head.get("x") or 0)
        oy = float(head.get("y") or 0)
        model_x = float(origin[0]) if origin else ox
        model_y = float(origin[1]) if len(origin) > 1 else oy
        return {
            "id": str(model_id),
            "name": _safe_name(attrs.get("title") or model_id, "easyeda_model"),
            "offset": (
                (model_x - ox) * 0.254,
                -(model_y - oy) * 0.254,
                float(attrs.get("z") or 0) * 0.254,
            ),
            "rotation": tuple(
                float(rotation[index]) if len(rotation) > index else 0.0
                for index in range(3)
            ),
        }
    return None


def _project_model_path(path: Path) -> str:
    try:
        relative = path.resolve().relative_to(PROJECT_DIR.resolve())
    except ValueError:
        import os

        relative = Path(os.path.relpath(path.resolve(), PROJECT_DIR.resolve()))
    return "$" + "{KIPRJMOD}/" + relative.as_posix()


def _download_3d(
    client: EasyedaClient,
    metadata: dict,
    overwrite: bool,
    name_override: str | None = None,
) -> tuple[str | None, dict]:
    PROJECT_3D_DIR.mkdir(parents=True, exist_ok=True)
    model_name = _safe_name(name_override or metadata["name"], "easyeda_model")
    step_path = PROJECT_3D_DIR / f"{model_name}.step"
    wrl_path = PROJECT_3D_DIR / f"{model_name}.wrl"

    if overwrite or not (step_path.exists() or wrl_path.exists()):
        obj_data, step_data = client.get_3d_model(metadata["id"])
        if step_data and (overwrite or not step_path.exists()):
            step_path.write_bytes(step_data)
        elif obj_data and (overwrite or not wrl_path.exists()):
            wrl_path.write_text(obj_to_vrml(obj_data), encoding="utf-8")

    available = step_path if step_path.exists() else wrl_path if wrl_path.exists() else None
    if available is None:
        return None, metadata
    return _project_model_path(available), metadata


def _create_distribution_zip(symbol_name: str, part_number: str, log=None) -> Path:
    """Export one imported component and move its distributable ZIP to input."""
    export_paths = _library_manager.export_symbols([symbol_name])
    if not export_paths:
        raise RuntimeError(f"The project exporter could not create a ZIP for {symbol_name}.")

    generated_zip = Path(export_paths[0])
    INPUT_ZIP_FOLDER.mkdir(parents=True, exist_ok=True)
    destination = INPUT_ZIP_FOLDER / generated_zip.name
    if destination.exists():
        destination = INPUT_ZIP_FOLDER / f"{generated_zip.stem}_{part_number}{generated_zip.suffix}"
        sequence = 2
        while destination.exists():
            destination = INPUT_ZIP_FOLDER / (
                f"{generated_zip.stem}_{part_number}_{sequence}{generated_zip.suffix}"
            )
            sequence += 1
    shutil.move(str(generated_zip), str(destination))
    if log:
        log(f"[OK] Created distribution ZIP in {INPUT_ZIP_FOLDER}: {destination.name}")
    return destination


def import_component(
    part_number: str,
    options: dict[str, bool],
    overwrite: bool = False,
    log=None,
    name_override: str | None = None,
) -> dict:
    """Fetch and add selected EasyEDA assets to the configured project libraries."""
    client = EasyedaClient()
    part_number = client.normalize_part_number(part_number)
    wants_symbol = bool(options.get("symbol"))
    wants_footprint = bool(options.get("footprint"))
    wants_model = bool(options.get("model"))
    if not (wants_symbol or wants_footprint or wants_model):
        raise ValueError("Select at least one asset type to import.")
    name_override = (name_override or "").strip() or None
    if name_override:
        name_override = _safe_name(name_override, "")
        if not name_override:
            raise ValueError("Enter a component name containing letters or numbers.")

    component = client.get_component(part_number)
    imported = []
    warnings = []

    symbol_asset = None
    if wants_symbol:
        symbol_asset = build_symbol(
            component,
            part_number,
            PROJECT_FOOTPRINT_LIB_NAME,
            name_override=name_override,
        )
        ensure_symbol_available(PROJECT_SYMBOL_LIB, symbol_asset[0], overwrite)

    footprint_asset = None
    if wants_footprint:
        footprint_asset = build_footprint(
            component,
            part_number,
            name_override=name_override,
        )
        footprint_file = PROJECT_FOOTPRINT_LIB / f"{footprint_asset[0]}.kicad_mod"
        if footprint_file.exists() and not overwrite:
            raise FileExistsError(f"Footprint '{footprint_file.name}' already exists.")

    model_path = None
    model_transform = None
    model_metadata = None
    if wants_model:
        model_metadata = _find_3d_metadata(component)
        if model_metadata:
            try:
                model_path, model_transform = _download_3d(
                    client,
                    model_metadata,
                    overwrite,
                    name_override=name_override,
                )
                if model_path:
                    imported.append("3D model")
                    if log:
                        log(f"[OK] Added or reused the 3D model for {part_number}.")
                else:
                    warnings.append("EasyEDA provided 3D metadata but no downloadable model.")
            except Exception as exc:
                warnings.append(f"Could not download the 3D model: {exc}")
        else:
            warnings.append("No 3D model is available for this component.")

    if symbol_asset:
        symbol_name, symbol_text = symbol_asset
        append_symbol(PROJECT_SYMBOL_LIB, symbol_text, symbol_name, overwrite)
        imported.append("symbol")
        if log:
            log(f"[OK] Added symbol '{symbol_name}' to {PROJECT_SYMBOL_LIB.name}.")

    if wants_footprint:
        footprint_name, footprint_text, _ = build_footprint(
            component,
            part_number,
            model_path=model_path,
            model_transform=model_transform,
            name_override=name_override,
        )
        footprint_file = PROJECT_FOOTPRINT_LIB / f"{footprint_name}.kicad_mod"
        write_footprint(footprint_file, footprint_text, overwrite)
        imported.append("footprint")
        if log:
            log(f"[OK] Added footprint '{footprint_name}' to {PROJECT_FOOTPRINT_LIB.name}.")

    archive_path = None
    if symbol_asset and footprint_asset:
        try:
            archive_path = _create_distribution_zip(
                symbol_asset[0],
                part_number,
                log=log,
            )
        except Exception as exc:
            warnings.append(f"Could not create distribution ZIP: {exc}")
    else:
        warnings.append(
            "Distribution ZIP not created; select both Symbol and Footprint to package the part."
        )

    if not imported:
        if warnings:
            raise ValueError(" ".join(warnings))
        raise ValueError("Select at least one asset type to import.")
    if log:
        for warning in warnings:
            log(f"[WARN] {part_number}: {warning}")
    resolved_name = name_override
    if not resolved_name:
        if symbol_asset:
            resolved_name = symbol_asset[0]
        elif footprint_asset:
            resolved_name = footprint_asset[0]
        elif model_metadata:
            resolved_name = model_metadata["name"]
    return {
        "part_number": part_number,
        "name": resolved_name or "",
        "imported": imported,
        "archive_path": str(archive_path) if archive_path else None,
        "warnings": warnings,
    }
