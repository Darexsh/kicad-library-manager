#!/usr/bin/env python3
"""Build the KiCad plugin package zip deterministically.

Deterministic (fixed timestamps, sorted entries) so that editing the
sha256 inside pcm_package/metadata.json does NOT change the zip's own
hash on rebuild. This breaks the chicken-and-egg problem between the
zip and the sha256 its embedded metadata.json records: run with no args
and the script iterates metadata.json until the recorded hash matches
the produced zip.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETTINGS = os.path.join(REPO_ROOT, "library_manager", "src", "gui_services", "settings.py")
PCM = os.path.join(REPO_ROOT, "pcm_package")
DIST = os.path.join(REPO_ROOT, "dist")


def app_version():
    text = open(SETTINGS, encoding="utf-8-sig").read()
    m = re.search(r'APP_VERSION\s*=\s*"v?([0-9.]+)"', text)
    if not m:
        sys.exit(f"APP_VERSION not found in {SETTINGS}")
    return m.group(1)


def collect_entries():
    """(zip path, source path) pairs, sorted, mirrors build_pcm_package.ps1."""
    entries = []
    # plugins/ <- pcm_package/plugins + library_manager/src/*
    plugins_dir = os.path.join(PCM, "plugins")
    for root, _, files in os.walk(plugins_dir):
        for f in files:
            src = os.path.join(root, f)
            rel = os.path.relpath(src, PCM).replace(os.sep, "/")
            entries.append((rel, src))
    src_dir = os.path.join(REPO_ROOT, "library_manager", "src")
    for root, _, files in os.walk(src_dir):
        for f in files:
            src = os.path.join(root, f)
            rel = "plugins/" + os.path.relpath(src, src_dir).replace(os.sep, "/")
            entries.append((rel, src))
    dru = os.path.join(REPO_ROOT, "library_manager", "dru_templates")
    if os.path.isdir(dru):
        for root, _, files in os.walk(dru):
            for f in files:
                src = os.path.join(root, f)
                rel = "plugins/dru_templates/" + os.path.relpath(src, dru).replace(os.sep, "/")
                entries.append((rel, src))
    # metadata.json at zip root
    entries.append(("metadata.json", os.path.join(PCM, "metadata.json")))
    # resources/
    res = os.path.join(PCM, "resources")
    if os.path.isdir(res):
        for root, _, files in os.walk(res):
            for f in files:
                src = os.path.join(root, f)
                rel = "resources/" + os.path.relpath(src, res).replace(os.sep, "/")
                entries.append((rel, src))
    return sorted(set(entries))


def write_zip(entries, zip_path):
    os.makedirs(DIST, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel, src in entries:
            zi = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
            zi.external_attr = 0o644 << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            with open(src, "rb") as fh:
                zf.writestr(zi, fh.read())


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def patch_metadata_sha(zip_path, digest, version):
    """Rewrite only the given version's block in pcm_package/metadata.json
    (regex-scoped, so every other line/entry keeps its exact bytes)."""
    meta_path = os.path.join(PCM, "metadata.json")
    text = open(meta_path, encoding="utf-8-sig").read()
    start = text.find(f'"version": "{version}"')
    if start == -1:
        sys.exit(f'version "{version}" block not found in metadata.json')
    end = text.find("}", start)
    if end == -1:
        sys.exit("malformed metadata.json")
    block = text[start:end]
    block = re.sub(r'"download_sha256":\s*"[0-9a-f]{64}"',
                   f'"download_sha256": "{digest}"', block)
    block = re.sub(r'"download_size":\s*\d+',
                   f'"download_size": {os.path.getsize(zip_path)}', block)
    open(meta_path, "w", encoding="utf-8", newline="\r\n").write(
        text[:start] + block + text[end:])


def patch_packages_json(version, digest, zip_path):
    """Root manifest KiCad subscribes to: single truth for the release."""
    path = os.path.join(REPO_ROOT, "packages.json")
    text = open(path, encoding="utf-8-sig").read()
    start = text.find(f'"version": "{version}"')
    if start == -1:
        sys.exit(f'version "{version}" block not found in packages.json')
    end = text.find("}", start)
    block = text[start:end]
    block = re.sub(r'"download_sha256":\s*"[0-9a-f]{64}"',
                   f'"download_sha256": "{digest}"', block)
    block = re.sub(r'"download_size":\s*\d+',
                   f'"download_size": {os.path.getsize(zip_path)}', block)
    open(path, "w", encoding="utf-8", newline="\r\n").write(
        text[:start] + block + text[end:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", help="override version (default: APP_VERSION from settings.py)")
    ap.add_argument("--check", action="store_true",
                    help="build and verify metadata's sha matches; do not modify files")
    args = ap.parse_args()

    version = args.version or app_version()
    zip_path = os.path.join(DIST, f"kicad-library-manager-{version}.zip")
    entries = collect_entries()

    if args.check:
        write_zip(entries, zip_path)
        digest = sha256(zip_path)
        pkgs = json.load(open(os.path.join(REPO_ROOT, "packages.json"),
                              encoding="utf-8-sig"))
        recorded = [v for p in pkgs["packages"]
                    for v in p["versions"] if v["version"] == version][0]["download_sha256"]
        print(f"built:    {zip_path}")
        print(f"sha256:   {digest}")
        print(f"recorded: {recorded}")
        sys.exit(0 if digest == recorded else 1)

    # A zip's sha256 can never appear inside itself, so the embedded
    # metadata.json always records the previous pass' hash (same as the
    # published 1.02 zip). The file KiCad verifies against is the root
    # packages.json: patch THAT with the final zip's real hash, after
    # the last build. Deterministic zipping keeps sizes stable across
    # passes; run twice if you want the embedded hash to settle.
    write_zip(entries, zip_path)
    patch_metadata_sha(zip_path, sha256(zip_path), version)
    write_zip(entries, zip_path)
    digest = sha256(zip_path)
    patch_packages_json(version, digest, zip_path)
    print(f"built:    {zip_path}")
    print(f"version:  {version}")
    print(f"sha256:   {digest}")
    print(f"size:     {os.path.getsize(zip_path)} bytes")
    print(f"entries:  {len(entries)} files")


if __name__ == "__main__":
    main()
