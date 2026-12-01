"""
The files the service worker precaches, and a fingerprint of them.

The worker serves these from its cache and only lets go when its cache
name changes, so the name is derived from the files themselves. One list
drives both: a file that is precached but not fingerprinted would stay
frozen for returning visitors, and keeping two hand-maintained lists in
agreement is the kind of bookkeeping this fingerprint exists to remove.
"""
import hashlib
from pathlib import Path

from flask import current_app

# Enough for the app to open with no network. '/' is deliberately absent:
# its content changes with every refresh, and precaching it is what let
# the globe serve yesterday's news indefinitely. Nothing third-party is
# here either — cache.addAll is atomic, so one blocked CDN request would
# leave a first visit with no worker at all.
PRECACHED = (
    '/manifest.json',
    '/static/css/style.min.css',
    '/static/css/globe.css',
    '/static/js/theme.js',
    '/static/js/app-init.js',
    '/static/js/sw-register.js',
    '/static/js/vitals.js',
    '/static/js/time.js',
    '/static/js/bookmarks.js',
    '/static/js/feed.js',
    '/static/js/globe.js',
    '/static/vendor/d3.v7.min.js',
    '/static/vendor/topojson-client.v3.min.js',
    '/static/vendor/countries-110m.json',
    '/static/vendor/inter-latin.woff2',
    '/static/vendor/inter-latin-ext.woff2',
    '/static/vendor/newspaper.svg',
)

STATIC_PREFIX = '/static/'


def asset_version() -> str:
    """
    A short hash of every precached static file's contents.

    Contents rather than size and modification time, because every deploy
    rewrites every file: deploy.sh chowns the checkout, so the next
    git reset --hard writes each file out again, identical but newly
    timestamped. A timestamp-based name changed on every deploy and made
    every returning visitor download everything again for nothing.

    Returns:
        str: Eight hex characters, stable while the files' contents are,
            and different as soon as any of them changes.
    """
    static_root = Path(current_app.static_folder)
    digest = hashlib.sha256()

    for entry in PRECACHED:
        if not entry.startswith(STATIC_PREFIX):
            continue

        path = static_root / entry[len(STATIC_PREFIX):]
        try:
            contents = hashlib.sha256(path.read_bytes()).hexdigest()
            digest.update(f'{entry}:{contents}'.encode())
        except OSError:
            # A missing file is itself a state worth distinguishing.
            digest.update(f'{entry}:missing'.encode())

    return digest.hexdigest()[:8]
