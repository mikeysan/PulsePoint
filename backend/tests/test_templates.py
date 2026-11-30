"""
Markup-level contracts the content security policy depends on.

script-src 'self' forbids an inline <script> body and an inline event
handler outright, so these have to be gone before the policy in
app/__init__.py can be tightened. They are also 543 lines of JavaScript
that belong in files regardless.
"""
import re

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
    handlers = re.findall(r'\son[a-z]+\s*=', client.get(path).data.decode())
    assert handlers == [], f'{path}: {set(handlers)}'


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
