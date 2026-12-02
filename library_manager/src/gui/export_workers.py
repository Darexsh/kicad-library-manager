"""Background tasks and subprocess helpers for KiCad exports."""

import csv
import os
import shutil
import subprocess
from pathlib import Path


def _find_kicad_cli_path() -> str | None:
    kicad_cli = shutil.which("kicad-cli")
    if kicad_cli:
        return kicad_cli

    if os.name == "nt":
        candidates = []
        for env_key in ("ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(env_key)
            if not base:
                continue
            kicad_root = Path(base) / "KiCad"
            if not kicad_root.exists():
                continue
            for bin_path in kicad_root.glob("*\\bin\\kicad-cli.exe"):
                candidates.append(bin_path)
        if candidates:
            return str(sorted(candidates)[-1])
    return None

def _find_svg_converter_path() -> tuple[str | None, str | None]:
    """
    Return (tool, mode) for converting SVG -> PNG.
    mode in {"magick", "rsvg", "inkscape"}.
    """
    magick = shutil.which("magick")
    if magick:
        return magick, "magick"
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        return rsvg, "rsvg"
    inkscape = shutil.which("inkscape")
    if inkscape:
        return inkscape, "inkscape"
    return None, None

def _subprocess_no_window_kwargs() -> dict:
    if os.name != "nt":
        return {}
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    return {"creationflags": subprocess.CREATE_NO_WINDOW, "startupinfo": startup}

def _normalize_bom_headers_inplace(bom_path: str) -> None:
    try:
        with open(bom_path, newline="", encoding="utf-8") as f:
            reader = list(csv.DictReader(f))
            fieldnames = reader[0].keys() if reader else []
    except Exception:
        return

    if not fieldnames:
        return

    fieldnames = list(fieldnames)
    mapped = ["Qty" if h == "Quantity" else h for h in fieldnames]
    if mapped == fieldnames:
        return

    try:
        with open(bom_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=mapped)
            writer.writeheader()
            for row in reader:
                writer.writerow({new: row.get(old, "") for new, old in zip(mapped, fieldnames)})
    except Exception:
        return

def _generate_bom_worker(schematic_path: str, bom_path: str, queue) -> None:
    try:
        kicad_cli = _find_kicad_cli_path()
        if not kicad_cli:
            queue.put(("error", "kicad-cli not found. Please add it to PATH or install KiCad."))
            return

        fields = "Reference,Value,Footprint,MNR,LCSC,${QUANTITY}"
        labels = "Reference,Value,Footprint,MNR,LCSC,Qty"
        cmd = [
            kicad_cli,
            "sch",
            "export",
            "bom",
            schematic_path,
            "--output",
            bom_path,
            "--fields",
            fields,
            "--labels",
            labels,
            "--exclude-dnp",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, **_subprocess_no_window_kwargs())
        if res.returncode != 0:
            err = res.stderr.strip() or res.stdout.strip() or "Unbekannter Fehler"
            queue.put(("error", f"BOM-Export fehlgeschlagen: {err}"))
            return

        _normalize_bom_headers_inplace(bom_path)
        queue.put(("ok", bom_path))
    except Exception as e:
        queue.put(("error", str(e)))

def _export_schematics_pdf_worker(
    schematic_paths: list[str],
    output_dir: str,
    project_dir: str,
    queue,
    export_format: str = "pdf",
    include_frame: bool = True,
    export_mode: str = "single",
) -> None:
    try:
        kicad_cli = _find_kicad_cli_path()
        if not kicad_cli:
            queue.put(("error", "kicad-cli not found. Please add it to PATH or install KiCad."))
            return

        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        total = len(schematic_paths)
        ok_count = 0
        errors = []
        warnings = []
        fmt = (export_format or "pdf").lower()
        mode = (export_mode or "single").lower()
        if mode in ("combined", "both") and len(schematic_paths) > 1:
            warnings.append("Combined schematic export is not supported; exporting individual files only.")
        converter, convert_mode = _find_svg_converter_path()

        for idx, sch in enumerate(schematic_paths, start=1):
            sch_path = Path(sch)
            label = sch_path.name
            try:
                queue.put(("log", f"[INFO] Exporting {fmt.upper()} {idx}/{total}: {label}"))
            except Exception:
                pass
            if fmt == "svg":
                cmd = [
                    kicad_cli,
                    "sch",
                    "export",
                    "svg",
                    str(sch_path),
                    "--output",
                    str(out_dir),
                    "-D",
                    f"KIPRJMOD={project_dir}",
                ]
                if not include_frame:
                    cmd.append("--exclude-drawing-sheet")
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    cwd=project_dir,
                    **_subprocess_no_window_kwargs(),
                )
                if res.returncode != 0:
                    err = res.stderr.strip() or res.stdout.strip() or "Unknown error"
                    errors.append(f"{label}: {err}")
                    continue
                matches = list(out_dir.glob(f"{sch_path.stem}*.svg"))
                if matches:
                    ok_count += 1
                else:
                    errors.append(f"{label}: SVG not generated.")
                continue

            if fmt == "png":
                cmd = [
                    kicad_cli,
                    "sch",
                    "export",
                    "svg",
                    str(sch_path),
                    "--output",
                    str(out_dir),
                    "-D",
                    f"KIPRJMOD={project_dir}",
                ]
                if not include_frame:
                    cmd.append("--exclude-drawing-sheet")
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    cwd=project_dir,
                    **_subprocess_no_window_kwargs(),
                )
                if res.returncode != 0:
                    err = res.stderr.strip() or res.stdout.strip() or "Unknown error"
                    errors.append(f"{label}: {err}")
                    continue
                if not converter:
                    errors.append(f"{label}: No SVG converter found (magick/rsvg/inkscape).")
                    continue
                svg_matches = list(out_dir.glob(f"{sch_path.stem}*.svg"))
                if not svg_matches:
                    errors.append(f"{label}: SVG not generated.")
                    continue
                converted_any = False
                for svg_path in svg_matches:
                    png_path = svg_path.with_suffix(".png")
                    try:
                        if convert_mode == "magick":
                            subprocess.run(
                                [converter, str(svg_path), str(png_path)],
                                capture_output=True,
                                text=True,
                                **_subprocess_no_window_kwargs(),
                            )
                        elif convert_mode == "rsvg":
                            subprocess.run(
                                [converter, str(svg_path), "-o", str(png_path)],
                                capture_output=True,
                                text=True,
                                **_subprocess_no_window_kwargs(),
                            )
                        elif convert_mode == "inkscape":
                            subprocess.run(
                                [converter, str(svg_path), "--export-type=png", f"--export-filename={png_path}"],
                                capture_output=True,
                                text=True,
                                **_subprocess_no_window_kwargs(),
                            )
                    except Exception as e:
                        warnings.append(f"{label}: SVG conversion failed: {e}")
                        continue
                    if png_path.exists():
                        converted_any = True
                if converted_any:
                    ok_count += 1
                else:
                    errors.append(f"{label}: PNG not generated.")
                continue

            out_path = out_dir / f"{sch_path.stem}.pdf"
            cmd = [
                kicad_cli,
                "sch",
                "export",
                "pdf",
                str(sch_path),
                "--output",
                str(out_path),
                "-D",
                f"KIPRJMOD={project_dir}",
            ]
            if not include_frame:
                cmd.append("--exclude-drawing-sheet")
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                cwd=project_dir,
                **_subprocess_no_window_kwargs(),
            )
            if res.returncode != 0:
                err = res.stderr.strip() or res.stdout.strip() or "Unknown error"
                if out_path.exists():
                    ok_count += 1
                    warnings.append(f"{label}: {err}")
                    continue
                errors.append(f"{label}: {err}")
                continue
            if out_path.exists():
                ok_count += 1
            else:
                errors.append(f"{label}: PDF not generated.")

        queue.put(("ok", ok_count, errors, warnings))
    except Exception as e:
        queue.put(("error", str(e)))

def _export_layers_img_worker(
    pcb_path: str,
    layers: list[str],
    output_dir: str,
    project_dir: str,
    queue,
    export_format: str = "png",
    include_frame: bool = True,
    export_mode: str = "single",
) -> None:
    try:
        kicad_cli = _find_kicad_cli_path()
        if not kicad_cli:
            queue.put(("error", "kicad-cli not found. Please add it to PATH or install KiCad."))
            return

        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        total = len(layers)
        ok_count = 0
        errors = []
        warnings = []
        fmt = (export_format or "png").lower()
        mode = (export_mode or "single").lower()
        do_single = mode in ("single", "both")
        do_combined = mode in ("combined", "both")
        converter, convert_mode = _find_svg_converter_path()

        def _svg_cmd(output_path: Path, layer_list: list[str], mode_single: bool) -> list[str]:
            cmd = [
                kicad_cli,
                "pcb",
                "export",
                "svg",
                str(pcb_path),
                "--output",
                str(output_path),
                "--layers",
                ",".join(layer_list),
                "-D",
                f"KIPRJMOD={project_dir}",
            ]
            if mode_single:
                cmd.append("--mode-single")
            if not include_frame:
                cmd += ["--exclude-drawing-sheet", "--page-size-mode", "2"]
            return cmd

        def _pdf_cmd(output_path: Path, layer_list: list[str]) -> list[str]:
            cmd = [
                kicad_cli,
                "pcb",
                "export",
                "pdf",
                str(pcb_path),
                "--output",
                str(output_path),
                "--layers",
                ",".join(layer_list),
                "-D",
                f"KIPRJMOD={project_dir}",
                "--mode-single",
            ]
            if include_frame:
                cmd.append("--include-border-title")
            return cmd

        def _run_cmd(cmd: list[str], label: str) -> tuple[bool, str]:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                cwd=project_dir,
                **_subprocess_no_window_kwargs(),
            )
            if res.returncode != 0:
                err = res.stderr.strip() or res.stdout.strip() or "Unknown error"
                return False, f"{label}: {err}"
            return True, ""

        def _normalize_pdf_output(target_path: Path, stem_fallback: str) -> None:
            """If kicad-cli creates a directory for multipage PDF, move the file into target_path."""
            try:
                if not target_path.exists() or target_path.is_file():
                    return
                pdf_candidates = list(target_path.glob("*.pdf"))
                if not pdf_candidates:
                    alt = target_path / f"{stem_fallback}.pdf"
                    if alt.exists():
                        pdf_candidates = [alt]
                if not pdf_candidates:
                    return
                src = pdf_candidates[0]
                dst = target_path.with_suffix(".pdf") if target_path.suffix.lower() != ".pdf" else target_path
                try:
                    if dst.exists():
                        dst.unlink()
                except Exception:
                    pass
                shutil.move(str(src), str(dst))
                try:
                    for child in target_path.iterdir():
                        try:
                            if child.is_file():
                                child.unlink()
                        except Exception:
                            pass
                    target_path.rmdir()
                except Exception:
                    pass
            except Exception:
                pass

        def _convert_svg_to_png(svg_path: Path, png_path: Path, label: str) -> tuple[bool, str, bool]:
            if not converter:
                return False, f"{label}: No SVG converter found (magick/rsvg/inkscape).", False
            try:
                if convert_mode == "magick":
                    subprocess.run(
                        [converter, str(svg_path), str(png_path)],
                        capture_output=True,
                        text=True,
                        **_subprocess_no_window_kwargs(),
                    )
                elif convert_mode == "rsvg":
                    subprocess.run(
                        [converter, str(svg_path), "-o", str(png_path)],
                        capture_output=True,
                        text=True,
                        **_subprocess_no_window_kwargs(),
                    )
                elif convert_mode == "inkscape":
                    subprocess.run(
                        [converter, str(svg_path), "--export-type=png", f"--export-filename={png_path}"],
                        capture_output=True,
                        text=True,
                        **_subprocess_no_window_kwargs(),
                    )
            except Exception as e:
                return False, f"{label}: SVG conversion failed: {e}", True
            return True, "", True

        pcb_stem = Path(pcb_path).stem

        def _log(msg: str) -> None:
            try:
                queue.put(("log", msg))
            except Exception:
                pass

        if do_single:
            for idx, layer in enumerate(layers, start=1):
                safe_layer = layer.replace("/", "_")
                _log(f"[INFO] Exporting layer {idx}/{total}: {layer}")
                if fmt == "svg":
                    svg_path = out_dir / f"{pcb_stem}_{safe_layer}.svg"
                    ok, err = _run_cmd(_svg_cmd(svg_path, [layer], True), layer)
                    if ok and svg_path.exists():
                        ok_count += 1
                    elif ok:
                        errors.append(f"{layer}: SVG not generated.")
                    else:
                        errors.append(err)
                elif fmt == "pdf":
                    pdf_path = out_dir / f"{pcb_stem}_{safe_layer}.pdf"
                    ok, err = _run_cmd(_pdf_cmd(pdf_path, [layer]), layer)
                    if ok and pdf_path.exists():
                        ok_count += 1
                    elif ok:
                        errors.append(f"{layer}: PDF not generated.")
                    else:
                        errors.append(err)
                else:
                    svg_path = out_dir / f"{pcb_stem}_{safe_layer}.svg"
                    png_path = out_dir / f"{pcb_stem}_{safe_layer}.png"
                    ok, err = _run_cmd(_svg_cmd(svg_path, [layer], True), layer)
                    if not ok:
                        errors.append(err)
                        continue
                    ok_conv, err_conv, used = _convert_svg_to_png(svg_path, png_path, layer)
                    if not ok_conv:
                        if png_path.exists():
                            ok_count += 1
                            warnings.append(err_conv)
                            continue
                        if used:
                            errors.append(err_conv)
                        else:
                            errors.append(err_conv)
                        continue
                    if png_path.exists():
                        ok_count += 1
                    else:
                        errors.append(f"{layer}: PNG export failed.")

        if do_combined:
            combined_label = "combined"
            if fmt == "svg":
                svg_path = out_dir / f"{pcb_stem}_combined.svg"
                _log("[INFO] Exporting combined layers...")
                ok, err = _run_cmd(_svg_cmd(svg_path, layers, True), combined_label)
                if ok and svg_path.exists():
                    ok_count += 1
                elif ok:
                    errors.append("Combined SVG not generated.")
                else:
                    errors.append(err)
            elif fmt == "pdf":
                pdf_path = out_dir / f"{pcb_stem}_combined.pdf"
                _log("[INFO] Exporting combined layers...")
                ok, err = _run_cmd(_pdf_cmd(pdf_path, layers), combined_label)
                if ok:
                    _normalize_pdf_output(pdf_path, pcb_stem)
                if ok and pdf_path.exists():
                    ok_count += 1
                elif ok:
                    errors.append("Combined PDF not generated.")
                else:
                    errors.append(err)
            else:
                svg_path = out_dir / f"{pcb_stem}_combined.svg"
                png_path = out_dir / f"{pcb_stem}_combined.png"
                _log("[INFO] Exporting combined layers...")
                ok, err = _run_cmd(_svg_cmd(svg_path, layers, True), combined_label)
                if not ok:
                    errors.append(err)
                else:
                    ok_conv, err_conv, used = _convert_svg_to_png(svg_path, png_path, combined_label)
                    if not ok_conv:
                        if png_path.exists():
                            ok_count += 1
                            warnings.append(err_conv)
                        else:
                            errors.append(err_conv)
                    elif png_path.exists():
                        ok_count += 1
                    else:
                        errors.append("Combined PNG not generated.")

        queue.put(("ok", ok_count, errors, warnings))
    except Exception as e:
        queue.put(("error", str(e)))

__all__ = [
    "_export_layers_img_worker",
    "_export_schematics_pdf_worker",
    "_find_kicad_cli_path",
    "_find_svg_converter_path",
    "_generate_bom_worker",
    "_normalize_bom_headers_inplace",
    "_subprocess_no_window_kwargs",
]
