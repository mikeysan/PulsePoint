"""
Fingerprint the static files the service worker caches.

The worker serves /static/* from its cache and only lets go when its
cache name changes, so the name is derived from the files themselves.
Without this, every future edit to a stylesheet or a script is invisible
to anyone who has visited before.
"""
import hashlib
from pathlib import Path

from flask import current_app

# The files whose contents decide whether a returning visitor is holding
# a stale copy. Images and fonts are left out: they are replaced rather
# than edited, and hashing them on every request would cost more than it
# saves.
FINGERPRINTED = (
    'css/style.min.css',
    'css/globe.css',
    'js/theme.js',
    'js/app-init.js',
    'js/sw-register.js',
    'js/vitals.js',
    'js/time.js',
    'js/bookmarks.js',
    'js/feed.js',
    'js/globe.js',
)


def asset_version() -> str:
    """
    A short hash of the cacheable static files' size and modification time.

    Returns:
        str: Eight hex characters, stable while the files are, and
            different as soon as any of them is touched.
    """
    static_root = Path(current_app.static_folder)
    digest = hashlib.sha256()

    for name in FINGERPRINTED:
        path = static_root / name
        try:
            stat = path.stat()
            digest.update(f'{name}:{stat.st_size}:{stat.st_mtime_ns}'.encode())
        except OSError:
            # A missing file is itself a state worth distinguishing.
            digest.update(f'{name}:missing'.encode())

    return digest.hexdigest()[:8]
