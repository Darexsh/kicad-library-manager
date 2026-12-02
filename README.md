<div align="center">

# KiCad Library Manager

### From component ZIPs to project-ready libraries.

One focused GUI for importing parts, maintaining design rules, preparing exports, and working with BOMs.

![Version 1.03](https://img.shields.io/badge/version-1.03-2563eb?style=flat-square)
![KiCad 9](https://img.shields.io/badge/KiCad-9.0-2563eb?style=flat-square)
![wxPython](https://img.shields.io/badge/interface-wxPython-2563eb?style=flat-square)

[Features](#what-it-does) · [Install](#installation) · [Run-from-source](#run-from-source) · [Build](#build-a-plugin-package)

</div>

---

## What it does

| Workspace | Use it to |
| --- | --- |
| **Import ZIP Archives** | Drop or select component archives, review symbol and asset checks, then import or purge parts. |
| **Export Project Symbols** | Select project symbols and create ZIP packages with linked footprint and 3D model validation. |
| **DRC Manager** | Apply a rules template based on the board's copper layer count, or edit the active `.kicad_dru` file directly. |
| **PCB Exports** | Export schematics and selected PCB layers as PDF or SVG, and create framed top/bottom board previews with KiCad's `kicad-cli`. |
| **EasyEDA** | Download selected symbols, footprints, and 3D models by LCSC part number into the configured project libraries. |
| **Mouser Auto Order** | Generate and parse BOMs, then continue the ordering workflow with Mouser. |

### A practical component workflow

1. Open a board in KiCad's PCB Editor and launch **KiCad Library Manager**.
2. Drop component ZIPs into the import area, or choose the folder that contains them.
3. Review the archive checks, then select **PROCESS / IMPORT**.
4. Export selected symbols when needed, or use **PURGE / DELETE** to remove imported parts.
5. In **DRC Manager**, either apply the layer-count template or edit the project's rules directly. Applying a template replaces the active rules file.

### Import components from EasyEDA

Open the **EasyEDA** tab and enter one or more LCSC part numbers, such as `C2040`. To assign custom names, enter comma-separated pairs such as `C2040=ESP32, C20197=ESP32-WROOM`. The selected symbol, footprint, and 3D model use that name and their links update automatically. When both the symbol and footprint are selected, the manager also creates an export-style ZIP and moves it into `library_input` for distribution. An internet connection is required. Existing assets are kept unless **Overwrite existing assets** is selected.

## Configure Mouser Auto Order

Submitting a cart reads the API key from `MOUSER_API_KEY`. Generating or loading a BOM does not require the key.

On Windows, add `MOUSER_API_KEY` as a **User** environment variable:

1. Search the Start menu for **Edit environment variables for your account**.
2. Under **User variables**, choose **New**. Set the variable name to `MOUSER_API_KEY` and its value to your Mouser API key.
3. Close and reopen KiCad so it receives the updated environment.

A machine-wide System variable is not required. Keep the key out of source files and commits.

## Installation

### Use the Plugin and Content Manager

1. Open **Plugin and Content Manager** in KiCad.
2. Add `https://ihysol.github.io/kicad-library-manager/repository.json` to the plugin repositories.
3. Update the repositories, install **KiCad Library Manager**, and restart KiCad.

### Install a release ZIP

1. Download the ZIP from the [Ihysol releases page](https://github.com/Ihysol/kicad-library-manager/releases).
2. In Plugin and Content Manager, choose **Install from File** and select the ZIP.
3. Restart KiCad.

## Run from source

Install the dependencies from the repository root:

```bash
python -m pip install -r library_manager/src/requirements.txt
```

Set `KLM_PROJECT_DIR` to the folder containing your `.kicad_pro` file, then launch the GUI from PowerShell:

```powershell
$env:KLM_PROJECT_DIR = "C:\path\to\your\project"
python library_manager/src/gui_wx.py
```

## Where your files go

The plugin creates its runtime folders automatically. The default location depends on how you launch it:

| Launch method | Runtime data folder |
| --- | --- |
| KiCad Plugin and Content Manager | `../data/klm_data/` relative to the project folder |
| Run from source | `klm_data/` inside the project folder |

Each runtime folder contains:

```text
klm_data/
├── library_input/    # Component ZIP files
├── library_output/   # Exported ZIP files
└── images/           # Generated board and project images
```

By default, shared symbol, footprint, and 3D model libraries are stored in sibling `data/symbols/`, `data/footprints/`, and `data/3dmodels/` folders. Set `KLM_DATA_DIR`, `KLM_SYMBOL_LIB`, `KLM_FOOTPRINT_DIR`, or `KLM_3D_DIR` to use custom locations. DRC templates are included in `library_manager/dru_templates/`.

## Build a plugin package

From PowerShell at the repository root, run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build_pcm_package.ps1
```

The versioned ZIP is created in `dist/`. Install it through **Plugin and Content Manager → Install from File**.

## Credits

- [Darexsh by Daniel Sichler](https://github.com/Darexsh) — feature development and implementation, code refactoring, bug fixes, GUI and workflow improvements, documentation, and testing.
