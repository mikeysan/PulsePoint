"""
Tests for per-feed health recording.

A failing feed is invisible today: the aggregator skips it and nothing
says so. Measured on 2026-11-30, two of thirty-five feeds were failing and
the Philippines — whose only feed returns 403 — was absent from the globe
entirely.
"""
from unittest.mock import patch

import pytest

from app import cache, create_app
from app.models import Article, FeedResult
from app.services.feed_health import record, snapshot


@pytest.fixture
def app():
    app = create_app('testing')
    app.config['TESTING'] = True

    ctx = app.app_context()
    ctx.push()
    # Health lives in the cache, which SimpleCache keeps for the life of
    # the process, so each test starts from nothing recorded.
    cache.clear()

    yield app

    ctx.pop()


def feeds(*specs):
    """Feed config dicts: (name, url, country_iso)."""
    return [
        {'name': name, 'url': url, 'country_iso': iso,
         'lat': 0.0, 'lng': 0.0, 'region_name': 'Somewhere'}
        for name, url, iso in specs
    ]


def ok_result(name, url, count=3):
    return FeedResult(
        source=name, url=url,
        articles=[Article(title=f'S{i}', link=f'{url}/{i}', summary='.',
                          source=name) for i in range(count)],
    )


def failed_result(name, url, error='HTTP 403'):
    return FeedResult(source=name, url=url, success=False, error=error)


def row_for(name):
    return next(r for r in snapshot()['feeds'] if r['name'] == name)


ONE = feeds(('Inquirer', 'http://ph.example/rss', 'PH'))


def test_a_failure_is_recorded_with_its_error(app):
    with patch.dict(app.config, {'RSS_FEEDS': ONE}):
        record([failed_result('Inquirer', 'http://ph.example/rss')])

        row = row_for('Inquirer')

    assert row['status'] == 'failing'
    assert row['error'] == 'HTTP 403'


def test_a_failure_does_not_clear_the_last_success(app):
    with patch.dict(app.config, {'RSS_FEEDS': ONE}):
        record([ok_result('Inquirer', 'http://ph.example/rss')])
        succeeded_at = row_for('Inquirer')['last_success_at']

        record([failed_result('Inquirer', 'http://ph.example/rss')])
        row = row_for('Inquirer')

    assert row['status'] == 'failing'
    assert row['last_success_at'] == succeeded_at


def test_a_success_resets_the_failure_streak(app):
    with patch.dict(app.config, {'RSS_FEEDS': ONE}):
        record([failed_result('Inquirer', 'http://ph.example/rss')])
        record([failed_result('Inquirer', 'http://ph.example/rss')])
        record([ok_result('Inquirer', 'http://ph.example/rss')])

        row = row_for('Inquirer')

    assert row['status'] == 'ok'
    assert row['consecutive_failures'] == 0


def test_consecutive_failures_accumulate(app):
    with patch.dict(app.config, {'RSS_FEEDS': ONE}):
        for _ in range(3):
            record([failed_result('Inquirer', 'http://ph.example/rss')])

        row = row_for('Inquirer')

    assert row['consecutive_failures'] == 3


def test_a_feed_that_parses_with_no_articles_counts_as_failing(app):
    """Daily Graphic Business News does this: success, zero articles.

    Indistinguishable from a working feed on a quiet day, and a news
    source does not have quiet days.
    """
    with patch.dict(app.config, {'RSS_FEEDS': ONE}):
        record([ok_result('Inquirer', 'http://ph.example/rss', count=0)])

        row = row_for('Inquirer')

    assert row['status'] == 'failing'
    assert row['article_count'] == 0


def test_an_unrecorded_feed_reports_as_not_checked(app):
    with patch.dict(app.config, {'RSS_FEEDS': ONE}):
        rows = snapshot()['feeds']

    assert [r['status'] for r in rows] == ['not checked']


def test_nothing_recorded_means_no_country_is_dark(app):
    """A cold cache must not read as total failure."""
    with patch.dict(app.config, {'RSS_FEEDS': ONE}):
        assert snapshot()['dark_countries'] == []


def test_a_record_for_a_removed_feed_is_not_listed(app):
    """The cache outlives an edit to feeds.json."""
    with patch.dict(app.config, {'RSS_FEEDS': ONE}):
        record([failed_result('Deleted', 'http://gone.example/rss')])

        names = [r['name'] for r in snapshot()['feeds']]

    assert names == ['Inquirer']


def test_a_country_is_dark_only_when_all_its_feeds_fail(app):
    pair = feeds(('A', 'http://a.example/rss', 'CA'),
                 ('B', 'http://b.example/rss', 'CA'))

    with patch.dict(app.config, {'RSS_FEEDS': pair}):
        record([failed_result('A', 'http://a.example/rss'),
                ok_result('B', 'http://b.example/rss')])
        assert snapshot()['dark_countries'] == []

        record([failed_result('B', 'http://b.example/rss')])
        dark = snapshot()['dark_countries']

    assert [d['iso'] for d in dark] == ['CA']
    assert dark[0]['name'] == 'Canada'


def test_a_country_outside_the_details_table_still_groups(app):
    """_get_country_details knows 18 codes; feeds.json is hand-edited."""
    unknown = feeds(('Elsewhere', 'http://zz.example/rss', 'ZZ'))

    with patch.dict(app.config, {'RSS_FEEDS': unknown}):
        record([failed_result('Elsewhere', 'http://zz.example/rss')])

        dark = snapshot()['dark_countries']

    assert dark == [{'iso': 'ZZ', 'name': 'ZZ'}]


def test_checked_at_is_the_fetch_time_not_the_read_time(app):
    """A report saying a feed was checked two minutes ago because that is
    when the page was opened is worse than no report."""
    with patch.dict(app.config, {'RSS_FEEDS': ONE}):
        record([failed_result('Inquirer', 'http://ph.example/rss')])

        first = row_for('Inquirer')['checked_at']
        second = row_for('Inquirer')['checked_at']
        assert first == second

        record([failed_result('Inquirer', 'http://ph.example/rss')])
        assert row_for('Inquirer')['checked_at'] != first


def test_snapshot_survives_a_cache_that_returns_nothing(app):
    """A page about failure must not itself fail."""
    with patch.dict(app.config, {'RSS_FEEDS': ONE}):
        record([ok_result('Inquirer', 'http://ph.example/rss')])

        with patch('app.services.feed_health.cache') as broken:
            broken.get.side_effect = RuntimeError('cache backend is down')
            result = snapshot()

    assert [r['status'] for r in result['feeds']] == ['not checked']
    assert result['dark_countries'] == []
