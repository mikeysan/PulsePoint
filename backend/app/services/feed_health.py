"""
What happened to each feed, the last time anyone asked.

A failing feed is otherwise invisible: the aggregator skips it and the
country's stories simply are not there. Health is recorded as a by-product
of the fetches that already happen, so it costs one cache write per feed
and describes exactly the data the pages are showing — not some other
moment a background poller happened to sample.
"""
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

from flask import current_app

from .. import cache
from .aggregator import _get_country_details

logger = logging.getLogger(__name__)

CACHE_KEY_PREFIX = 'feed_health:'

# A week, so "last succeeded" survives a quiet night and still means
# something on a Monday morning.
HEALTH_TTL_SECONDS = 604800

STATUS_OK = 'ok'
STATUS_FAILING = 'failing'
STATUS_UNKNOWN = 'not checked'


def _is_healthy(result) -> bool:
    """
    Whether a fetch actually delivered news.

    Zero articles counts as failing. One feed does this today: it parses,
    reports success, and returns nothing, which is indistinguishable from
    a working feed on a quiet day — and a news source does not have quiet
    days.
    """
    return bool(result.success and result.articles)


def _read(url: str) -> Dict[str, Any]:
    """The stored record for a feed, or an empty one."""
    try:
        return cache.get(CACHE_KEY_PREFIX + url) or {}
    except Exception as exc:
        # A page whose subject is failure must not itself fail.
        logger.warning("Could not read health for %s: %s", url, exc)
        return {}


def record(results: List[Any]) -> None:
    """
    Store the outcome of a fetch, one entry per feed.

    Args:
        results: The FeedResult list a fetch returned.
    """
    checked_at = datetime.now(timezone.utc).isoformat()

    for result in results:
        previous = _read(result.url)
        healthy = _is_healthy(result)

        entry = {
            'name': result.source,
            'ok': healthy,
            'error': None if healthy else (result.error or 'no articles'),
            'article_count': len(result.articles),
            'checked_at': checked_at,
            'last_success_at': (
                checked_at if healthy else previous.get('last_success_at')
            ),
            'consecutive_failures': (
                0 if healthy else previous.get('consecutive_failures', 0) + 1
            ),
        }

        try:
            cache.set(CACHE_KEY_PREFIX + result.url, entry,
                      timeout=HEALTH_TTL_SECONDS)
        except Exception as exc:
            logger.warning("Could not record health for %s: %s",
                           result.source, exc)


def snapshot() -> Dict[str, Any]:
    """
    Every configured feed's state, and the countries left with nothing.

    Rows come from RSS_FEEDS rather than from the cache's own keys, so a
    feed removed from feeds.json disappears and a new one shows up as
    'not checked' without anything else being edited.

    Returns:
        dict: feeds (list of rows), dark_countries (list of
            {'iso', 'name'}), working (int), total (int)
    """
    rows = []
    by_country: Dict[str, List[bool]] = {}

    for feed in current_app.config['RSS_FEEDS']:
        stored = _read(feed['url'])
        checked = bool(stored)
        healthy = bool(stored.get('ok'))

        rows.append({
            'name': feed.get('name', feed['url']),
            'url': feed['url'],
            'country_iso': feed.get('country_iso'),
            'status': (
                STATUS_OK if healthy
                else STATUS_FAILING if checked
                else STATUS_UNKNOWN
            ),
            'error': stored.get('error'),
            'article_count': stored.get('article_count'),
            'checked_at': stored.get('checked_at'),
            'last_success_at': stored.get('last_success_at'),
            'consecutive_failures': stored.get('consecutive_failures', 0),
        })

        iso = feed.get('country_iso')
        if iso:
            # An unchecked feed is not evidence of failure, so it counts
            # as working here: a cold cache must not read as every
            # country having gone dark.
            by_country.setdefault(iso, []).append(healthy or not checked)

    dark = [
        {'iso': iso, 'name': _get_country_details(iso).get('name') or iso}
        for iso, states in by_country.items()
        if not any(states)
    ]

    return {
        'feeds': rows,
        'dark_countries': dark,
        'working': sum(1 for row in rows if row['status'] == STATUS_OK),
        'total': len(rows),
    }
