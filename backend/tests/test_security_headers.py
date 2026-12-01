"""
What the production content security policy permits, and what it forbids.

Talisman only runs when TALISMAN_FORCE_HTTPS is set, which ProductionConfig
does. Verified against this code with that switch on: before the delivery
layer was fixed, the globe loaded nothing at all under this policy — d3
came from d3js.org, the atlas from unpkg.com, and five script blocks were
inline.
"""
import pytest

from app import create_app


# Talisman reads this to decide the request was already secure; without
# it every response is a redirect to https.
HTTPS = {'X-Forwarded-Proto': 'https'}


@pytest.fixture
def production_client(monkeypatch):
    """A client for the app as production configures it."""
    monkeypatch.setenv('SECRET_KEY', 'test-only')
    monkeypatch.setenv('CACHE_TYPE', 'SimpleCache')

    with create_app('production').test_client() as client:
        yield client


@pytest.fixture
def policy(production_client):
    """The Content-Security-Policy a production response carries."""
    response = production_client.get('/api/health', headers=HTTPS)

    header = response.headers.get('Content-Security-Policy')
    assert header, 'production sent no policy at all'
    return header


def directive(policy, name):
    for part in policy.split(';'):
        tokens = part.split()
        if tokens and tokens[0] == name:
            return tokens[1:]
    return None


def test_scripts_come_from_this_project_or_jsdelivr(policy):
    """jsdelivr stays: the feed page loads Bootstrap from it."""
    assert directive(policy, 'script-src') == [
        "'self'", 'https://cdn.jsdelivr.net'
    ]


def test_script_src_permits_no_inline(policy):
    assert "'unsafe-inline'" not in directive(policy, 'script-src')


def test_style_src_permits_inline(policy):
    """base.html inlines critical CSS deliberately, and 16 style
    attributes remain across the globe and the feed."""
    assert "'unsafe-inline'" in directive(policy, 'style-src')


def test_fonts_and_connections_are_first_party(policy):
    """Inter is self-hosted and the only thing fetched is this app's API."""
    assert directive(policy, 'font-src') == ["'self'"]
    assert directive(policy, 'connect-src') == ["'self'"]


def test_no_third_party_script_origins_beyond_jsdelivr(policy):
    for origin in ('d3js.org', 'unpkg.com', 'fonts.googleapis.com'):
        assert origin not in policy


def test_the_worker_may_fetch_what_it_caches(production_client):
    """The worker fetches Bootstrap from jsdelivr on the pages' behalf, and
    a worker runs under the policy served with its own script, not the
    page's. Under the pages' connect-src 'self' every one of those fetches
    failed: once production mode went live on 2026-12-01, /feed and
    /sources lost Bootstrap for any visitor whose worker installed after
    it."""
    import re

    response = production_client.get('/sw.js', headers=HTTPS)
    worker = response.get_data(as_text=True)

    listed = re.search(r'CACHEABLE_ORIGINS = \[(.*?)\]', worker, re.S)
    assert listed, 'the worker no longer lists the origins it caches from'
    origins = re.findall(r"'(https://[^']+)'", listed.group(1))
    assert origins, 'the worker lists no third-party origin'

    allowed = directive(response.headers['Content-Security-Policy'],
                        'connect-src')
    for origin in origins:
        assert origin in allowed, f'the worker caches {origin} but may not fetch it'
