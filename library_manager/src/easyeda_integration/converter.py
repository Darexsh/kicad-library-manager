"""Convert common EasyEDA symbol and footprint records into KiCad libraries."""

import json
import math
import re
from pathlib import Path

from sexpdata import Symbol, dumps, loads


_EE_UNIT_MM = 0.254
_SYMBOL_UNIT_MM = 0.254
_SYMBOL_GRID_PX = 5
_FOOTPRINT_SCHEMA = 20241229
_LAYER_NAMES = {
    1: "F.Cu",
    2: "B.Cu",
    3: "F.SilkS",
    4: "B.SilkS",
    5: "F.Paste",
    6: "B.Paste",
    7: "F.Mask",
    8: "B.Mask",
    9: "F.CrtYd",
    10: "Edge.Cuts",
    11: "*.Cu",
    12: "Cmts.User",
    13: "F.Fab",
    14: "B.Fab",
    15: "Dwgs.User",
    99: "F.CrtYd",
}
_SOLID_REGION_LAYERS = {3, 4, 13, 14, 99}
_SOLID_REGION_TYPES = {"solid", "npth"}


def _number(value, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError):
        return default


def _fmt(value: float) -> str:
    value = round(float(value), 5)
    if abs(value) < 0.000005:
        value = 0.0
    return f"{value:.5f}".rstrip("0").rstrip(".") or "0"


def _quote(value) -> str:
    return json.dumps(str(value), ensure_ascii=False)


def _safe_name(value: str, fallback: str) -> str:
    value = re.sub(r"[^A-Za-z0-9_+.-]+", "_", str(value or "").strip())
    return value.strip("._") or fallback


def _point(x, y, origin_x, origin_y, scale):
    return (
        _fmt((_number(x) - origin_x) * scale),
        _fmt(-(_number(y) - origin_y) * scale),
    )


def _footprint_point(x, y, origin_x, origin_y, scale):
    """Convert EasyEDA footprint coordinates without flipping its Y axis."""
    return (
        _fmt((_number(x) - origin_x) * scale),
        _fmt((_number(y) - origin_y) * scale),
    )


def _shape_parts(shape) -> tuple[str, list[str]]:
    if isinstance(shape, dict):
        kind = str(shape.get("type") or shape.get("shapeType") or "")
        fields = shape.get("data") or shape.get("fields") or []
        if isinstance(fields, str):
            fields = fields.split("~")
        return kind.upper(), [str(field) for field in fields]
    parts = str(shape).split("~")
    return (parts[0].upper() if parts else ""), parts[1:]


def _symbol_data(component: dict) -> dict:
    data = component.get("dataStr")
    if not isinstance(data, dict):
        raise ValueError("This EasyEDA component has no schematic symbol data.")
    if not isinstance(data.get("shape"), list):
        raise ValueError("EasyEDA returned an unsupported symbol format.")
    return data


def _symbol_pin(fields, origin_x, origin_y) -> str | None:
    raw = "~".join(fields)
    segments = raw.split("^^")
    settings = segments[0].split("~")
    if len(settings) < 7 or settings[0].lower() in {"hide", "0", "false"}:
        return None

    pin_type = {
        "0": "unspecified",
        "1": "input",
        "2": "output",
        "3": "bidirectional",
        "4": "power_in",
    }.get(settings[1], "unspecified")
    x_delta = (
        round((_number(settings[3]) - origin_x) / _SYMBOL_GRID_PX)
        * _SYMBOL_GRID_PX
    )
    y_delta = (
        round((_number(settings[4]) - origin_y) / _SYMBOL_GRID_PX)
        * _SYMBOL_GRID_PX
    )
    x = _fmt(x_delta * _SYMBOL_UNIT_MM)
    y = _fmt(-y_delta * _SYMBOL_UNIT_MM)
    # EasyEDA's pin angle points toward the symbol body; KiCad uses the opposite.
    rotation = (int(_number(settings[5])) + 180) % 360
    number = settings[2].strip()
    if len(segments) > 4:
        num_data = segments[4].split("~")
        if len(num_data) > 4 and num_data[4].strip():
            number = num_data[4].strip()
    name = ""
    if len(segments) > 3:
        name_data = segments[3].split("~")
        if len(name_data) > 4 and name_data[4].strip():
            name = name_data[4].strip()
    pin_path = segments[2].split("~")[0] if len(segments) > 2 else ""
    horizontal = re.findall(r"[hH]\s*(-?[0-9.]+)", pin_path)
    vertical = re.findall(r"[vV]\s*(-?[0-9.]+)", pin_path)
    pin_length = abs(_number(horizontal[-1] if horizontal else vertical[-1] if vertical else 10))
    length = max(_SYMBOL_UNIT_MM, round(pin_length * _SYMBOL_UNIT_MM / 1.27) * 1.27)
    font = "(effects (font (size 1.27 1.27)))"
    return (
        f"(pin {pin_type} line (at {x} {y} {rotation}) (length {_fmt(length)}) "
        f"(name {_quote(name)} {font}) (number {_quote(number)} {font}))"
    )


def _symbol_primitive(kind, fields, origin_x, origin_y) -> str | None:
    if kind == "R":
        values = fields
        if len(values) >= 5 and values[2] == "":
            x, y, width, height = map(_number, (values[0], values[1], values[3], values[4]))
        elif len(values) >= 6:
            x, y, width, height = map(_number, (values[0], values[1], values[4], values[5]))
        else:
            return None
        x1, y1 = _point(x, y, origin_x, origin_y, _SYMBOL_UNIT_MM)
        x2, y2 = _point(x + width, y + height, origin_x, origin_y, _SYMBOL_UNIT_MM)
        return (
            f"(rectangle (start {x1} {y1}) (end {x2} {y2}) "
            "(stroke (width 0) (type default)) (fill (type background)))"
        )
    if kind == "C" and len(fields) >= 4:
        x, y = _point(fields[0], fields[1], origin_x, origin_y, _SYMBOL_UNIT_MM)
        radius = _fmt(_number(fields[2]) * _SYMBOL_UNIT_MM)
        return (
            f"(circle (center {x} {y}) (radius {radius}) "
            f"(stroke (width 0) (type default)) (fill (type background)))"
        )
    if kind in {"PL", "PG", "PT"} and fields:
        values = re.findall(r"-?\d+(?:\.\d+)?", fields[0])
        points = []
        for index in range(0, len(values) - 1, 2):
            px, py = _point(values[index], values[index + 1], origin_x, origin_y, _SYMBOL_UNIT_MM)
            points.append(f"(xy {px} {py})")
        if len(points) < 2:
            return None
        fill_type = "background" if kind == "PG" and len(fields) > 4 and fields[4] != "none" else "none"
        return (
            f"(polyline (pts {' '.join(points)}) (stroke (width 0) (type default)) "
            f"(fill (type {fill_type})))"
        )
    if kind == "E" and len(fields) >= 5:
        cx, cy = _number(fields[0]), _number(fields[1])
        rx, ry = _number(fields[2]), _number(fields[3])
        points = []
        for step in range(25):
            angle = 2 * math.pi * step / 24
            px, py = _point(
                cx + rx * math.cos(angle),
                cy + ry * math.sin(angle),
                origin_x,
                origin_y,
                _SYMBOL_UNIT_MM,
            )
            points.append(f"(xy {px} {py})")
        return (
            f"(polyline (pts {' '.join(points)}) (stroke (width 0) (type default)) "
            "(fill (type background)))"
        )
    return None


def build_symbol(
    component: dict,
    part_number: str,
    footprint_library_name: str,
    name_override: str | None = None,
) -> tuple[str, str]:
    data = _symbol_data(component)
    head = data.get("head") or {}
    properties = head.get("c_para") or {}
    name = _safe_name(
        name_override or properties.get("name") or component.get("title"),
        part_number,
    )
    bbox = data.get("BBox") or {}
    subparts = component.get("subparts")
    if isinstance(subparts, list) and subparts:
        first_subpart = (
            subparts[0].get("dataStr") or {}
            if isinstance(subparts[0], dict)
            else {}
        )
        shared_head = first_subpart.get("head") or {}
        origin_x = _number(shared_head.get("x", head.get("x")))
        origin_y = _number(shared_head.get("y", head.get("y")))
        symbol_units = [data]
        for subpart in subparts:
            unit_data = subpart.get("dataStr") if isinstance(subpart, dict) else None
            if (
                isinstance(unit_data, dict)
                and isinstance(unit_data.get("shape"), list)
                and unit_data["shape"]
            ):
                symbol_units.append(unit_data)
    elif bbox:
        origin_x = _number(bbox.get("x")) + _number(bbox.get("width")) / 2
        origin_y = _number(bbox.get("y")) + _number(bbox.get("height")) / 2
        symbol_units = [data]
    else:
        origin_x = _number(head.get("x"))
        origin_y = _number(head.get("y"))
        symbol_units = [data]

    origin_x = round(origin_x / _SYMBOL_GRID_PX) * _SYMBOL_GRID_PX
    origin_y = round(origin_y / _SYMBOL_GRID_PX) * _SYMBOL_GRID_PX

    reference = _safe_name(properties.get("pre") or "U", "U").replace("?", "")
    package_name = _safe_name(
        name_override or properties.get("package"), ""
    )
    footprint_ref = f"{footprint_library_name}:{package_name}" if package_name else ""
    lcsc = component.get("lcsc") or {}
    datasheet = lcsc.get("url") or f"https://www.lcsc.com/datasheet/{part_number}.pdf"
    description = component.get("description") or ""

    unit_drawings = []
    for unit_index, unit_data in enumerate(symbol_units, start=1):
        if not isinstance(unit_data.get("shape"), list):
            continue
        drawings = []
        for shape in unit_data["shape"]:
            kind, fields = _shape_parts(shape)
            primitive = (
                _symbol_pin(fields, origin_x, origin_y)
                if kind == "P"
                else _symbol_primitive(kind, fields, origin_x, origin_y)
            )
            if primitive:
                drawings.append(primitive)
        if drawings:
            unit_name = f"{name}_{unit_index}_1" if len(symbol_units) > 1 else f"{name}_0_1"
            unit_drawings.append(f"(symbol {_quote(unit_name)} {' '.join(drawings)})")

    pin_count = sum(unit.count("(pin ") for unit in unit_drawings)
    if pin_count == 0:
        raise ValueError(f"No schematic pins were found for {part_number}.")

    property_font = "(effects (font (size 1.27 1.27)))"
    hidden_font = "(effects (font (size 1.27 1.27)) (hide yes))"
    properties_sexp = [
        f"(property \"Reference\" {_quote(reference)} (at 0 2.54 0) {property_font})",
        f"(property \"Value\" {_quote(name)} (at 0 0 0) {property_font})",
        f"(property \"Footprint\" {_quote(footprint_ref)} (at 0 0 0) {hidden_font})",
        f"(property \"Datasheet\" {_quote(datasheet)} (at 0 0 0) {hidden_font})",
        f"(property \"Description\" {_quote(description)} (at 0 0 0) {hidden_font})",
        f"(property \"LCSC\" {_quote(part_number)} (at 0 0 0) {hidden_font})",
    ]
    body = " ".join(unit_drawings)
    symbol_text = (
        f"(symbol {_quote(name)} (pin_names (offset 0.254)) "
        f"(exclude_from_sim no) (in_bom yes) (on_board yes) "
        f"{' '.join(properties_sexp)} "
        f"{body})"
    )
    return name, symbol_text


def append_symbol(library_path: Path, symbol_text: str, name: str, overwrite: bool) -> None:
    library_path.parent.mkdir(parents=True, exist_ok=True)
    if library_path.exists():
        root = loads(library_path.read_text(encoding="utf-8"))
        if not isinstance(root, list) or not root or str(root[0]) != "kicad_symbol_lib":
            raise ValueError(f"{library_path.name} is not a valid KiCad symbol library.")
    else:
        root = [
            Symbol("kicad_symbol_lib"),
            [Symbol("version"), 20241209],
            [Symbol("generator"), "kicad_library_manager"],
            [Symbol("generator_version"), "1.03"],
        ]

    parsed_symbol = loads(symbol_text)
    existing_index = next(
        (
            index
            for index, item in enumerate(root)
            if isinstance(item, list)
            and len(item) > 1
            and str(item[0]) == "symbol"
            and str(item[1]) == name
        ),
        None,
    )
    if existing_index is not None:
        if not overwrite:
            raise FileExistsError(f"Symbol '{name}' already exists in {library_path.name}.")
        root[existing_index] = parsed_symbol
    else:
        root.append(parsed_symbol)
    library_path.write_text(dumps(root, pretty_print=True), encoding="utf-8")


def ensure_symbol_available(library_path: Path, name: str, overwrite: bool) -> None:
    """Reject an existing symbol before the import writes any related assets."""
    if not library_path.exists():
        return
    root = loads(library_path.read_text(encoding="utf-8"))
    if not isinstance(root, list) or not root or str(root[0]) != "kicad_symbol_lib":
        raise ValueError(f"{library_path.name} is not a valid KiCad symbol library.")
    exists = any(
        isinstance(item, list)
        and len(item) > 1
        and str(item[0]) == "symbol"
        and str(item[1]) == name
        for item in root
    )
    if exists and not overwrite:
        raise FileExistsError(f"Symbol '{name}' already exists in {library_path.name}.")


def _layer(layer_id: str) -> str:
    return _LAYER_NAMES.get(int(_number(layer_id)), "Dwgs.User")


def _path_points(path: str, origin_x, origin_y):
    points = []
    tokens = re.findall(r"[MLHVZmlhvz]|-?\d+(?:\.\d+)?", path or "")
    x = y = 0.0
    index = 0
    command = None
    while index < len(tokens):
        token = tokens[index]
        if token in "MLHVZmlhvz":
            command = token
            index += 1
            if command in "Zz":
                continue
        if command in ("M", "L", "m", "l") and index + 1 < len(tokens):
            nx, ny = _number(tokens[index]), _number(tokens[index + 1])
            if command in ("m", "l"):
                nx += x
                ny += y
            x, y = nx, ny
            index += 2
        elif command in ("H", "h") and index < len(tokens):
            nx = _number(tokens[index])
            x = x + nx if command == "h" else nx
            index += 1
        elif command in ("V", "v") and index < len(tokens):
            ny = _number(tokens[index])
            y = y + ny if command == "v" else ny
            index += 1
        else:
            index += 1
            continue
        px, py = _footprint_point(x, y, origin_x, origin_y, _EE_UNIT_MM)
        points.append((px, py))
    return points


def _fp_graphic(kind, fields, origin_x, origin_y):
    if kind == "TRACK" and len(fields) >= 4:
        coords = [_number(item) for item in fields[3].split()]
        layer = _layer(fields[1])
        width = _fmt(max(_number(fields[0]) * _EE_UNIT_MM, 0.05))
        lines = []
        for index in range(0, len(coords) - 3, 2):
            x1, y1 = _footprint_point(
                coords[index], coords[index + 1], origin_x, origin_y, _EE_UNIT_MM
            )
            x2, y2 = _footprint_point(
                coords[index + 2], coords[index + 3], origin_x, origin_y, _EE_UNIT_MM
            )
            lines.append(
                f"(fp_line (start {x1} {y1}) (end {x2} {y2}) "
                f"(stroke (width {width}) (type default)) (layer {_quote(layer)}))"
            )
        return lines
    if kind == "RECT" and len(fields) >= 6:
        x, y, width, height = map(_number, fields[:4])
        layer = _layer(fields[4])
        x1, y1 = _footprint_point(x, y, origin_x, origin_y, _EE_UNIT_MM)
        x2, y2 = _footprint_point(
            x + width, y + height, origin_x, origin_y, _EE_UNIT_MM
        )
        line_width = _fmt(max(_number(fields[7] if len(fields) > 7 else 1) * _EE_UNIT_MM, 0.05))
        edges = [(x1, y1, x2, y1), (x2, y1, x2, y2), (x2, y2, x1, y2), (x1, y2, x1, y1)]
        return [
            f"(fp_line (start {a} {b}) (end {c} {d}) "
            f"(stroke (width {line_width}) (type default)) (layer {_quote(layer)}))"
            for a, b, c, d in edges
        ]
    if kind == "CIRCLE" and len(fields) >= 6:
        x, y = _footprint_point(
            fields[0], fields[1], origin_x, origin_y, _EE_UNIT_MM
        )
        ex, ey = _footprint_point(
            _number(fields[0]) + _number(fields[2]),
            fields[1],
            origin_x,
            origin_y,
            _EE_UNIT_MM,
        )
        layer = _layer(fields[4])
        width = _fmt(max(_number(fields[3]) * _EE_UNIT_MM, 0.05))
        return [
            f"(fp_circle (center {x} {y}) (end {ex} {ey}) "
            f"(stroke (width {width}) (type default)) (fill none) (layer {_quote(layer)}))"
        ]
    if kind == "SOLIDREGION" and len(fields) >= 4:
        layer_id = int(_number(fields[0], -1))
        region_type = fields[3].strip().lower()
        if layer_id not in _SOLID_REGION_LAYERS or region_type not in _SOLID_REGION_TYPES:
            return []
        points = _path_points(fields[2], origin_x, origin_y)
        if len(points) >= 3:
            xy = " ".join(f"(xy {x} {y})" for x, y in points)
            fill = "none" if layer_id == 99 else "solid"
            return [
                f"(fp_poly (pts {xy}) (stroke (width 0.05) (type default)) "
                f"(fill {fill}) (layer {_quote(_layer(fields[0]))}))"
            ]
    return []


def _fp_pad(fields, origin_x, origin_y) -> tuple[str, bool] | None:
    if len(fields) < 10:
        return None
    shape = fields[0].upper()
    x, y = _footprint_point(fields[1], fields[2], origin_x, origin_y, _EE_UNIT_MM)
    width = max(_number(fields[3]) * _EE_UNIT_MM, 0.05)
    height = max(_number(fields[4]) * _EE_UNIT_MM, 0.05)
    layer_id = int(_number(fields[5]))
    number = fields[7].strip() or ""
    drill_radius = _number(fields[8])
    rotation = _number(fields[10] if len(fields) > 10 else 0)
    rotation = rotation - 360 if rotation > 180 else rotation
    pad_kind = "thru_hole" if drill_radius > 0 else "smd"
    if drill_radius > 0 and len(fields) > 14 and fields[14].upper() == "N":
        pad_kind = "np_thru_hole"
    pad_shape = {
        "RECT": "rect",
        "ELLIPSE": "oval",
        "OVAL": "oval",
        "POLYGON": "rect",
    }.get(shape, "circle")
    layers = (
        '"*.Cu" "*.Mask"'
        if pad_kind != "smd"
        else '"B.Cu" "B.Paste" "B.Mask"'
        if layer_id == 2
        else '"F.Cu" "F.Paste" "F.Mask"'
    )
    drill = f" (drill {_fmt(drill_radius * 2 * _EE_UNIT_MM)})" if drill_radius > 0 else ""
    sexpr = (
        f"(pad {_quote(number)} {pad_kind} {pad_shape} "
        f"(at {x} {y} {_fmt(rotation)}) (size {_fmt(width)} {_fmt(height)})"
        f"{drill} (layers {layers}))"
    )
    return sexpr, pad_kind == "thru_hole"


def _fp_hole(fields, origin_x, origin_y) -> str | None:
    if len(fields) < 3:
        return None
    x, y = _footprint_point(fields[0], fields[1], origin_x, origin_y, _EE_UNIT_MM)
    diameter = max(_number(fields[2]) * 2 * _EE_UNIT_MM, 0.2)
    return (
        f"(pad \"\" np_thru_hole circle (at {x} {y}) "
        f"(size {_fmt(diameter)} {_fmt(diameter)}) "
        f"(drill {_fmt(diameter)}) (layers \"*.Cu\" \"*.Mask\"))"
    )


def build_footprint(
    component: dict,
    part_number: str,
    model_path: str | None = None,
    model_transform: dict | None = None,
    name_override: str | None = None,
) -> tuple[str, str, bool]:
    package = component.get("packageDetail") or {}
    data = package.get("dataStr")
    if not isinstance(data, dict) or not isinstance(data.get("shape"), list):
        raise ValueError("This EasyEDA component has no supported footprint data.")
    head = data.get("head") or {}
    meta = head.get("c_para") or {}
    name = _safe_name(
        name_override or meta.get("package") or package.get("title"),
        part_number,
    )
    origin_x = _number(head.get("x"))
    origin_y = _number(head.get("y"))

    graphics = []
    pads = []
    has_through_hole = False
    for shape in data.get("shape", []):
        kind, fields = _shape_parts(shape)
        if kind == "PAD":
            pad = _fp_pad(fields, origin_x, origin_y)
            if pad:
                pads.append(pad[0])
                has_through_hole |= pad[1]
        elif kind == "HOLE":
            hole = _fp_hole(fields, origin_x, origin_y)
            if hole:
                pads.append(hole)
        else:
            graphics.extend(_fp_graphic(kind, fields, origin_x, origin_y))

    info = component.get("description") or ""
    attr = "through_hole" if has_through_hole else "smd"
    pieces = [
        f"(footprint {_quote(name)}",
        f"(version {_FOOTPRINT_SCHEMA})",
        '(generator "kicad_library_manager")',
        '(layer "F.Cu")',
        f"(descr {_quote(info)})",
        f"(tags {_quote(part_number)})",
        f"(attr {attr})",
        '(fp_text reference "REF**" (at 0 -1.5) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.15))))',
        f"(fp_text value {_quote(name)} (at 0 1.5) (layer \"F.Fab\") (effects (font (size 1 1) (thickness 0.15))))",
        *graphics,
        *pads,
    ]

    transform = model_transform or {}
    if model_path:
        offset = transform.get("offset", (0, 0, 0))
        rotation = transform.get("rotation", (0, 0, 0))
        pieces.append(
            f"(model {_quote(model_path)} "
            f"(offset (xyz {_fmt(offset[0])} {_fmt(offset[1])} {_fmt(offset[2])})) "
            "(scale (xyz 1 1 1)) "
            f"(rotate (xyz {_fmt(rotation[0])} {_fmt(rotation[1])} {_fmt(rotation[2])})))"
        )
    pieces.append(")")
    return name, "\n  ".join(pieces), has_through_hole


def write_footprint(path: Path, footprint_text: str, overwrite: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not overwrite:
        raise FileExistsError(f"Footprint '{path.name}' already exists.")
    path.write_text(footprint_text, encoding="utf-8")


def obj_to_vrml(obj_text: str) -> str:
    vertices = []
    faces = []
    for line in obj_text.splitlines():
        fields = line.strip().split()
        if not fields:
            continue
        if fields[0] == "v" and len(fields) >= 4:
            vertices.append(tuple(_number(value) / 25.4 for value in fields[1:4]))
        elif fields[0] == "f" and len(fields) >= 4:
            face = []
            for field in fields[1:]:
                raw_index = int(field.split("/", 1)[0])
                face.append(raw_index - 1 if raw_index > 0 else len(vertices) + raw_index)
            faces.append(face)
    if not vertices or not faces:
        raise ValueError("EasyEDA returned an OBJ file without mesh geometry.")
    point_text = ",\n      ".join(
        f"{_fmt(x)} {_fmt(y)} {_fmt(z)}" for x, y, z in vertices
    )
    face_text = ", ".join(
        " ".join(str(index) for index in face) + " -1" for face in faces
    )
    return (
        "#VRML V2.0 utf8\nShape {\n  appearance Appearance {\n"
        "    material Material { diffuseColor 0.72 0.72 0.72 }\n"
        "  }\n  geometry IndexedFaceSet {\n    solid FALSE\n"
        f"    coord Coordinate {{ point [ {point_text} ] }}\n"
        f"    coordIndex [ {face_text} ]\n"
        "  }\n}\n"
    )
