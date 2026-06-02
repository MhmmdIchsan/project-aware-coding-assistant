"""
compat.py — Cross-platform compatibility utilities.

All path operations in this project should use these helpers
instead of os.path.basename, os.path.join with string concat, etc.

Windows-specific issues this module addresses:
  1. os.path.basename fails on forward-slash paths on some Windows builds
     → use pathlib.Path.name instead
  2. os.path.relpath separator is OS-dependent
     → always convert to forward slash for dot-notation keys
  3. Case-insensitive filesystem (Windows) vs case-sensitive (Linux)
     → normalize string comparisons to .lower() where appropriate
  4. Empty string vs None for missing paths
     → use is_valid_path() for consistent checks
"""

from __future__ import annotations

import os
from pathlib import Path


def file_stem(file_path: str) -> str:
    """
    Cross-platform equivalent of os.path.basename(p).replace('.php','').
    Uses pathlib.Path.stem which handles both / and \\ separators.

    Example:
        file_stem('/a/b/2024_create_posts_table.php')
        → '2024_create_posts_table'
    """
    return Path(file_path).stem


def file_name(file_path: str) -> str:
    """
    Cross-platform file name (with extension).
    Uses pathlib.Path.name.
    """
    return Path(file_path).name


def to_dot_notation(file_path: str, base_dir: str, strip_suffix: str = ".blade.php") -> str:
    """
    Convert a file path relative to base_dir into dot-notation.
    Always uses forward-slash logic regardless of OS.

    Example (Windows):
        to_dot_notation(
            'C:\\views\\posts\\index.blade.php',
            'C:\\views'
        ) → 'posts.index'
    """
    rel = os.path.relpath(file_path, base_dir)
    # Normalize to forward slash regardless of OS
    rel = rel.replace("\\", "/")
    if strip_suffix and rel.endswith(strip_suffix):
        rel = rel[: -len(strip_suffix)]
    return rel.replace("/", ".")


def is_valid_path(path: str) -> bool:
    """
    Return True if path is a non-empty string pointing to an existing file.
    Handles both empty string and None gracefully.
    """
    return bool(path) and os.path.isfile(path)


def is_valid_dir(path: str) -> bool:
    """Return True if path is a non-empty string pointing to an existing directory."""
    return bool(path) and os.path.isdir(path)


def normalize_path(path: str) -> str:
    """
    Normalize a path to use the OS-native separator.
    Useful for consistent path comparisons.
    """
    return str(Path(path))