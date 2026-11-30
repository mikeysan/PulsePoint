"""
Markup-level contracts the content security policy depends on.

script-src 'self' forbids an inline <script> body and an inline event
handler outright, so these have to be gone before the policy in
app/__init__.py can be tightened. They are also 543 lines of JavaScript
that belong in files regardless.
"""
import pytest
from bs4 import BeautifulSoup


PAGES = ['/globe', '/feed']


def _soup(client, path):
    return BeautifulSoup(client.get(path).data, 'html.parser')


@pytest.mark.parametrize('path', PAGES)
def test_no_inline_script_blocks(client, path):
    inline = [s for s in _soup(client, path).find_all('script')
              if not s.get('src') and (s.string or '').strip()]
    assert inline == [], f'{len(inline)} inline block(s) on {path}'


@pytest.mark.parametrize('path', PAGES)
def test_no_inline_event_handlers(client, path):
    """Any on*= attribute, not just onclick: base.html promoted its
    async stylesheets with an inline onload, which the policy forbids
    just the same."""
    handlers = {
        name
        for tag in _soup(client, path).find_all(True)
        for name in tag.attrs
        if name.startswith('on')
    }
    assert handlers == set(), f'{path}: {handlers}'


@pytest.mark.parametrize('path', PAGES)
def test_the_theme_script_still_runs_before_first_paint(client, path):
    """Moved to a file it must stay blocking and stay in <head>, or the
    page paints in the wrong theme and visibly flips."""
    head = _soup(client, path).head
    theme = [s for s in head.find_all('script', src=True)
             if s['src'].endswith('theme.js')]

    assert len(theme) == 1, f'theme script not in <head> on {path}'
    assert not theme[0].has_attr('defer')
    assert not theme[0].has_attr('async')


def test_the_service_worker_is_not_cached_forever(client):
    """routes.py sets no-cache on /sw.js; add_performance_headers must not
    overwrite it. A shared cache in front of Flask handing out a year-old
    worker would undo every service worker fix."""
    headers = client.get('/sw.js').headers['Cache-Control']

    assert 'immutable' not in headers
    assert 'no-cache' in headers


def test_the_manifest_icon_is_first_party(client):
    """img-src is 'self' and data:, so an icon on a CDN cannot load, and
    the installed app would have none offline either."""
    import json as _json

    manifest = _json.loads(client.get('/manifest.json').data)
    for icon in manifest.get('icons', []):
        assert not icon['src'].startswith('http'), icon['src']


def test_critical_css_is_inlined_in_production():
    """style-src keeps 'unsafe-inline' because of this block. Unpinned, a
    future removal would leave the exemption there for no reason. The
    testing config sets DEBUG, which takes the other branch, so this
    builds a production app."""
    import os
    from app import create_app

    os.environ.setdefault('SECRET_KEY', 'test-only')
    app = create_app('production')

    with app.test_client() as production:
        body = production.get('/feed', headers={'X-Forwarded-Proto': 'https'}).data

    assert b'--color-bg' in body


def _cache_name(client):
    import re as _re
    body = client.get('/sw.js').data.decode()
    match = _re.search(r"CACHE_NAME = '([^']+)'", body)
    assert match, 'no CACHE_NAME in the served worker'
    return match.group(1)


def test_the_cache_name_changes_when_a_static_file_changes(client):
    """The worker is cache-first over /static/*, and nothing versions
    those URLs, so edits stay frozen for returning visitors until the
    cache name changes. Deriving it from the files makes that automatic
    instead of something to remember."""
    import os
    import time
    from pathlib import Path

    before = _cache_name(client)

    watched = (Path(__file__).parents[2]
               / 'frontend' / 'static' / 'js' / 'globe.js')
    original = watched.stat().st_mtime
    try:
        os.utime(watched, (original + 10, original + 10))
        after = _cache_name(client)
    finally:
        os.utime(watched, (original, original))

    assert before != after, f'cache name did not move: {before}'


def test_the_cache_name_is_stable_when_nothing_changes(client):
    """It must not churn per request, or every load evicts the cache."""
    assert _cache_name(client) == _cache_name(client)


def test_the_cache_name_covers_every_precached_static_file(client):
    """The worker is cache-first over everything it precaches, so a file
    it precaches but does not fingerprint stays frozen for returning
    visitors. The atlas is the one that bites: swapping in a
    higher-resolution one would not invalidate anything."""
    import os
    import re as _re
    from pathlib import Path

    static_root = Path(__file__).parents[2] / 'frontend' / 'static'
    listed = _re.findall(r'["\'](/static/[^"\']+)["\']',
                         client.get('/sw.js').data.decode())
    assert listed, 'the worker precaches nothing'

    for entry in listed:
        path = static_root / entry[len('/static/'):]
        before = _cache_name(client)
        original = path.stat().st_mtime
        try:
            os.utime(path, (original + 10, original + 10))
            after = _cache_name(client)
        finally:
            os.utime(path, (original, original))

        assert before != after, f'{entry} is precached but not fingerprinted'
