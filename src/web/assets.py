"""Versioned frontend URLs: `/static/x.js` becomes `/static/x.js?v=<stamp>` in the page and the stylesheet.

The stamp is `<version>-<build>` of a release image. Without a build id (a source checkout) it is the version plus a hash of
the static files' names, sizes and modification times, so an edit still changes every URL. A request whose `v` equals the
current stamp is immutable (see `is_current_versioned`); everything else keeps `no-cache`.
"""
from __future__ import annotations

import hashlib
import os
import re
import time
from pathlib import Path

from src.utils.version import app_build, app_version

_HASH_TTL_SECONDS = 2.0
_hash_cache: tuple[float, str] | None = None

_HTML_ATTR = re.compile(r'(\b(?:href|src)=")(/static/[^"?#]+)"')
_CSS_URL = re.compile(r"""(url\(\s*["']?)(/static/[^"')?#\s]+)""")


def _clean(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "-", value)


def _tree_hash(root: Path) -> str:
    global _hash_cache
    now = time.monotonic()
    if _hash_cache and now - _hash_cache[0] < _HASH_TTL_SECONDS:
        return _hash_cache[1]
    digest = hashlib.sha1()
    for folder, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(files):
            path = Path(folder) / name
            try:
                info = path.stat()
            except OSError:
                continue
            digest.update(f"{path.relative_to(root)}:{info.st_size}:{info.st_mtime_ns}\n".encode())
    value = digest.hexdigest()[:8]
    _hash_cache = (now, value)
    return value


def static_stamp(root: Path) -> str:
    """The cache-busting stamp of the running frontend (also the service worker's cache name suffix)."""
    build = app_build()
    parts = (app_version(), build if build else _tree_hash(root))
    return _clean("-".join(parts))


def version_html(text: str, stamp: str) -> str:
    return _HTML_ATTR.sub(lambda m: f'{m.group(1)}{m.group(2)}?v={stamp}"', text)


def version_css(text: str, stamp: str) -> str:
    return _CSS_URL.sub(lambda m: f"{m.group(1)}{m.group(2)}?v={stamp}", text)
