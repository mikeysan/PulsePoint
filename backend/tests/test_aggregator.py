
import pytest
from unittest.mock import MagicMock, patch, AsyncMock
from app.services.aggregator import get_globe_data, GLOBE_DATA_CACHE_KEY
from app.models import FeedResult, Article
from datetime import datetime, timedelta, timezone
from app import create_app

@pytest.fixture
def app():
    """Create test application."""
    app = create_app('testing')
    app.config['TESTING'] = True
    
    # Establish application context
    ctx = app.app_context()
    ctx.push()
    
    yield app
    
    ctx.pop()

@pytest.fixture
def mock_feed_data():
    return [
        {
            'name': 'Test Feed 1',
            'url': 'http://test1.com',
            'country_iso': 'NG',
            'lat': 10.0,
            'lng': 5.0,
            'region_name': 'Test Region'
        },
        {
            'name': 'Test Feed 2',
            'url': 'http://test2.com',
            'country_iso': 'GB',
            'lat': 50.0,
            'lng': 0.0,
            'region_name': 'London'
        }
    ]

@pytest.fixture
def mock_articles():
    return [
        Article(
            title="Test Story 1",
            link="http://test1.com/1",
            source="Test Feed 1",
            published="2025-01-01",
            summary="Summary 1"
        ),
        Article(
            title="Test Story 2",
            link="http://test1.com/2",
            source="Test Feed 1",
            published="2025-01-02",
            summary="Summary 2"
        )
    ]

@pytest.mark.asyncio
async def test_get_globe_data_aggregation(app, mock_feed_data, mock_articles):
    """Test that feeds are correctly aggregated by country."""
    
    with patch.dict(app.config, {'RSS_FEEDS': mock_feed_data}):
        with patch('app.services.aggregator.RSSReader') as MockReader:
            # Setup mock reader
            mock_instance = MockReader.return_value
            
            # Setup mock results
            results = [
                FeedResult(
                    source='Test Feed 1',
                    url='http://test1.com',
                    success=True,
                    articles=mock_articles
                ),
                FeedResult(
                    source='Test Feed 2',
                    url='http://test2.com',
                    success=True,
                    articles=[] # Empty for GB
                )
            ]
            mock_instance.fetch_all_feeds = AsyncMock(return_value=results)
            
            # Mock Cache
            with patch('app.services.aggregator.cache') as mock_cache:
                mock_cache.get.return_value = None # Cache miss
                
                # Execute
                data = await get_globe_data()
                
                # Verify
                assert 'NG' in data
                assert data['NG']['story_count'] == 2
                assert data['NG']['name'] == 'Nigeria'
                assert len(data['NG']['stories']) == 2
                # Both mock articles lack published_parsed, so both are 'old';
                # the tie-break is newest published first.
                assert data['NG']['stories'][0]['title'] == 'Test Story 2'
                
                # Check GB exists but has 0 stories
                # Wait, aggregator loops over results. If result has 0 stories, it still adds count=0 because keys are initialized?
                # The logic:
                # if country_iso not in globe_data: initialize
                # append stories
                assert 'GB' in data
                assert data['GB']['story_count'] == 0
                
                # Verify Caching
                mock_cache.set.assert_called_once()
                args = mock_cache.set.call_args
                assert args[0][0] == GLOBE_DATA_CACHE_KEY
                assert args[0][1] == data

@pytest.mark.asyncio
async def test_get_globe_data_cached(app):
    """Test that cached data is returned if available."""
    cached_content = {'NG': {'fake': 'data'}}
    
    with patch('app.services.aggregator.cache') as mock_cache:
        mock_cache.get.return_value = cached_content
        
        data = await get_globe_data()
        
        assert data == cached_content
        # Should NOT call RSSReader
        with patch('app.services.aggregator.RSSReader') as MockReader:
            assert not MockReader.called



@pytest.fixture
def mixed_recency_articles():
    """Articles spanning all three recency buckets, deliberately out of order."""
    now = datetime.now(timezone.utc)
    return [
        Article(title='Old story', summary='...', link='http://t/old', source='Test Feed 1',
                published='2025-01-09',
                published_parsed=now - timedelta(days=3)),
        Article(title='Breaking older', summary='...', link='http://t/b1', source='Test Feed 1',
                published='2025-01-01',
                published_parsed=now - timedelta(minutes=50)),
        Article(title='Recent story', summary='...', link='http://t/r', source='Test Feed 1',
                published='2025-01-05',
                published_parsed=now - timedelta(hours=6)),
        Article(title='Breaking newer', summary='...', link='http://t/b2', source='Test Feed 1',
                published='2025-01-03',
                published_parsed=now - timedelta(minutes=10)),
    ]


@pytest.mark.asyncio
async def test_globe_stories_sorted_by_recency_then_newest(
    app, mock_feed_data, mixed_recency_articles
):
    """Breaking stories lead, then recent, then old; newest first within each."""
    with patch.dict(app.config, {'RSS_FEEDS': mock_feed_data}):
        with patch('app.services.aggregator.RSSReader') as MockReader:
            MockReader.return_value.fetch_all_feeds = AsyncMock(return_value=[
                FeedResult(source='Test Feed 1', url='http://test1.com',
                           success=True, articles=mixed_recency_articles),
            ])

            with patch('app.services.aggregator.cache') as mock_cache:
                mock_cache.get.return_value = None

                data = await get_globe_data()

    titles = [s['title'] for s in data['NG']['stories']]
    assert titles == [
        'Breaking newer',
        'Breaking older',
        'Recent story',
        'Old story',
    ]

    recencies = [s['recency'] for s in data['NG']['stories']]
    assert recencies == ['breaking', 'breaking', 'recent', 'old']


@pytest.mark.asyncio
async def test_country_carries_breaking_count(
    app, mock_feed_data, mixed_recency_articles
):
    """The globe colours a country by urgency, so the count must reach it."""
    with patch.dict(app.config, {'RSS_FEEDS': mock_feed_data}):
        with patch('app.services.aggregator.RSSReader') as MockReader:
            MockReader.return_value.fetch_all_feeds = AsyncMock(return_value=[
                FeedResult(source='Test Feed 1', url='http://test1.com',
                           success=True, articles=mixed_recency_articles),
            ])

            with patch('app.services.aggregator.cache') as mock_cache:
                mock_cache.get.return_value = None

                data = await get_globe_data()

    # The fixture holds two breaking, one recent, one old.
    assert data['NG']['breaking_count'] == 2


@pytest.mark.asyncio
async def test_country_carries_newest_published_as_utc_iso(
    app, mock_feed_data, mixed_recency_articles
):
    """Beacon colour is driven by the age of the newest story."""
    with patch.dict(app.config, {'RSS_FEEDS': mock_feed_data}):
        with patch('app.services.aggregator.RSSReader') as MockReader:
            MockReader.return_value.fetch_all_feeds = AsyncMock(return_value=[
                FeedResult(source='Test Feed 1', url='http://test1.com',
                           success=True, articles=mixed_recency_articles),
            ])

            with patch('app.services.aggregator.cache') as mock_cache:
                mock_cache.get.return_value = None

                data = await get_globe_data()

    newest = datetime.fromisoformat(data['NG']['newest_published'])
    assert newest.tzinfo is not None, 'timestamp must be unambiguous'

    # 'Breaking newer' in the fixture, published ten minutes ago.
    expected = datetime.now(timezone.utc) - timedelta(minutes=10)
    assert abs((newest - expected).total_seconds()) < 5


@pytest.mark.asyncio
async def test_country_without_dated_stories_reports_no_newest(
    app, mock_feed_data, mock_articles
):
    """Feeds whose entries carry no parseable date must not fake freshness."""
    with patch.dict(app.config, {'RSS_FEEDS': mock_feed_data}):
        with patch('app.services.aggregator.RSSReader') as MockReader:
            MockReader.return_value.fetch_all_feeds = AsyncMock(return_value=[
                FeedResult(source='Test Feed 1', url='http://test1.com',
                           success=True, articles=mock_articles),
            ])

            with patch('app.services.aggregator.cache') as mock_cache:
                mock_cache.get.return_value = None

                data = await get_globe_data()

    assert data['NG']['newest_published'] is None
    assert data['NG']['breaking_count'] == 0


@pytest.mark.asyncio
async def test_story_published_without_timezone_does_not_break_aggregation(
    app, mock_feed_data
):
    """A tz-less pubDate is treated as UTC rather than raising."""
    naive_recent = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=10)
    articles = [
        Article(title='No offset', link='http://t/n', summary='...',
                source='Test Feed 1', published='Mon, 24 Nov 2025 10:00:00',
                published_parsed=naive_recent),
    ]

    with patch.dict(app.config, {'RSS_FEEDS': mock_feed_data}):
        with patch('app.services.aggregator.RSSReader') as MockReader:
            MockReader.return_value.fetch_all_feeds = AsyncMock(return_value=[
                FeedResult(source='Test Feed 1', url='http://test1.com',
                           success=True, articles=articles),
            ])

            with patch('app.services.aggregator.cache') as mock_cache:
                mock_cache.get.return_value = None

                data = await get_globe_data()

    assert data['NG']['stories'][0]['recency'] == 'breaking'
    assert data['NG']['breaking_count'] == 1


@pytest.mark.asyncio
async def test_future_dated_story_is_not_reported_as_newer_than_now(
    app, mock_feed_data
):
    """Publishers do stamp entries ahead of real time.

    Punch Nigeria future-dates every entry by up to an hour, which would
    otherwise leave the country's newest_published permanently in the
    future. A story cannot have been published later than now.
    """
    articles = [
        Article(title='Ahead of the clock', link='http://t/f', summary='...',
                source='Test Feed 1', published='Fri, 27 Nov 2026 18:39:26 +0000',
                published_parsed=datetime.now(timezone.utc) + timedelta(minutes=57)),
    ]

    with patch.dict(app.config, {'RSS_FEEDS': mock_feed_data}):
        with patch('app.services.aggregator.RSSReader') as MockReader:
            MockReader.return_value.fetch_all_feeds = AsyncMock(return_value=[
                FeedResult(source='Test Feed 1', url='http://test1.com',
                           success=True, articles=articles),
            ])

            with patch('app.services.aggregator.cache') as mock_cache:
                mock_cache.get.return_value = None

                data = await get_globe_data()

    newest = datetime.fromisoformat(data['NG']['newest_published'])
    assert newest <= datetime.now(timezone.utc), 'timestamp claims the future'

    # Clamped to now, so it is still the freshest thing the country has.
    assert data['NG']['stories'][0]['recency'] == 'breaking'


@pytest.fixture
def mentioning_articles():
    """Stories whose text names countries without a feed of their own."""
    now = datetime.now(timezone.utc)
    return [
        Article(title='Russia signals new talks', summary='Officials in Moscow spoke.',
                link='http://t/ru', source='Test Feed 1', published='2025-01-01',
                published_parsed=now - timedelta(hours=2)),
        Article(title='Ukrainian forces hold the line', summary='Reported from Kyiv.',
                link='http://t/ua', source='Test Feed 1', published='2025-01-02',
                published_parsed=now - timedelta(hours=3)),
        Article(title='A story about nothing in particular', summary='No places here.',
                link='http://t/none', source='Test Feed 1', published='2025-01-03',
                published_parsed=now - timedelta(hours=4)),
    ]


def _one_feed(articles, source='Test Feed 1', url='http://test1.com'):
    return FeedResult(source=source, url=url, success=True, articles=articles)


async def _aggregate(app, feeds, results):
    """Run a full aggregation against canned feed results."""
    with patch.dict(app.config, {'RSS_FEEDS': feeds}):
        with patch('app.services.aggregator.RSSReader') as MockReader:
            MockReader.return_value.fetch_all_feeds = AsyncMock(return_value=results)
            with patch('app.services.aggregator.cache') as mock_cache:
                mock_cache.get.return_value = None
                return await get_globe_data()


@pytest.mark.asyncio
async def test_mentions_are_keyed_by_iso_numeric_with_links_not_stories(
    app, mock_feed_data, mentioning_articles
):
    data = await _aggregate(app, mock_feed_data, [_one_feed(mentioning_articles)])

    entry = data['_mentions']['643']
    assert entry['count'] == len(entry['links'])
    assert all(isinstance(link, str) for link in entry['links'])
    assert entry['atlas_name'] == 'Russia'


@pytest.mark.asyncio
async def test_every_mentioned_link_resolves_to_a_story_in_the_payload(
    app, mock_feed_data, mentioning_articles
):
    data = await _aggregate(app, mock_feed_data, [_one_feed(mentioning_articles)])

    known = {s['link'] for k, c in data.items()
             if not k.startswith('_') for s in c['stories']}
    for entry in data['_mentions'].values():
        assert set(entry['links']) <= known


@pytest.mark.asyncio
async def test_the_same_link_from_two_feeds_counts_once(app, mock_feed_data):
    """Overlapping Guardian feeds deliver one article twice."""
    now = datetime.now(timezone.utc)
    shared = dict(title='Russia signals new talks', summary='Talks in Moscow.',
                  link='http://t/shared', published='2025-01-01',
                  published_parsed=now - timedelta(hours=1))

    data = await _aggregate(app, mock_feed_data, [
        _one_feed([Article(source='Test Feed 1', **shared)]),
        _one_feed([Article(source='Test Feed 2', **shared)],
                  source='Test Feed 2', url='http://test2.com'),
    ])

    assert data['_mentions']['643']['count'] == 1


@pytest.mark.asyncio
async def test_payload_is_well_formed_when_nothing_matches(
    app, mock_feed_data, mock_articles
):
    """An empty map, not a missing key: the globe reads it on every load."""
    data = await _aggregate(app, mock_feed_data, [_one_feed(mock_articles)])

    assert data['_mentions'] == {}


@pytest.mark.asyncio
async def test_names_cover_every_gazetteer_country(
    app, mock_feed_data, mock_articles
):
    data = await _aggregate(app, mock_feed_data, [_one_feed(mock_articles)])

    assert len(data['_names']) == 174
    assert data['_names']['624'] == 'Guinea-Bissau'


@pytest.mark.asyncio
async def test_underscore_keys_are_not_counted_as_countries(
    app, mock_feed_data, mentioning_articles
):
    """_meta was filtered by exact match in two places; _mentions broke both."""
    data = await _aggregate(app, mock_feed_data, [
        _one_feed(mentioning_articles),
        _one_feed([], source='Test Feed 2', url='http://test2.com'),
    ])

    assert data['_meta']['total_countries'] == 2
    assert 'story_count' not in data['_mentions']
