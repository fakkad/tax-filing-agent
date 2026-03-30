"""Directory scanner with checksum-based change detection."""

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional


def file_checksum(path: Path) -> str:
    """Compute SHA-256 checksum of a file."""
    sha = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha.update(chunk)
    return sha.hexdigest()


def scan_directories(scan_dirs: list[Path]) -> dict[str, dict]:
    """
    Scan directories for tax documents, deduplicating by checksum.

    Returns:
        dict keyed by canonical path, value has checksum, mtime, name
    """
    seen: dict[str, str] = {}  # checksum -> first path seen
    result: dict[str, dict] = {}

    for scan_dir in scan_dirs:
        if not scan_dir.exists():
            continue
        for ext in ["**/*.pdf", "**/*.xls", "**/*.xlsx"]:
            for f in sorted(scan_dir.glob(ext)):
                try:
                    checksum = file_checksum(f)
                except OSError:
                    continue
                if checksum in seen:
                    # Duplicate file — skip, but note it
                    continue
                seen[checksum] = str(f)
                result[str(f)] = {
                    "path": str(f),
                    "name": f.name,
                    "checksum": checksum,
                    "mtime": os.path.getmtime(f),
                    "size": f.stat().st_size,
                }

    return result


def load_state(state_path: Path) -> dict:
    """Load previous run state from JSON file."""
    if not state_path.exists():
        return {}
    try:
        return json.loads(state_path.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def save_state(state_path: Path, state: dict) -> None:
    """Save current run state to JSON file."""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2))


def classify_changes(
    current: dict[str, dict],
    previous: dict,
) -> tuple[list[str], list[str], list[str]]:
    """
    Compare current scan against previous state.

    Returns:
        (new_files, modified_files, unchanged_files)
    """
    prev_docs = previous.get("documents", {})

    new_files = []
    modified_files = []
    unchanged_files = []

    for path, info in current.items():
        if path not in prev_docs:
            new_files.append(path)
        elif prev_docs[path]["checksum"] != info["checksum"]:
            modified_files.append(path)
        else:
            unchanged_files.append(path)

    return new_files, modified_files, unchanged_files
