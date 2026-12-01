"""KiCad Plugin and Content Manager entry point."""

from .plugin import KiCadLibraryManager

KiCadLibraryManager().register()
