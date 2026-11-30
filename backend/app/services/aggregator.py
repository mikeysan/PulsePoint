
import logging
from datetime import datetime, timezone
from typing import Dict, Any, List
from flask import current_app
from utils.gazetteer_loader import load_gazetteer

from .. import cache
from ..utils.security import sanitize_html
from .geotag import tag
from .rss_reader import RSSReader

logger = logging.getLogger(__name__)

# Cache key for globe data
# v2: the payload gained _mentions and _names. A stale v1 entry would
# leave the coverage view with nothing to draw for up to CACHE_RSS_TIMEOUT.
GLOBE_DATA_CACHE_KEY = 'globe_data_v2'

# Sort priority for story recency; higher is more urgent.
RECENCY_RANK = {'breaking': 2, 'recent': 1, 'old': 0}

async def get_globe_data() -> Dict[str, Any]:
    """
    Fetches all RSS feeds and reorganizes them into a country-based structure
    suitable for the 3D Globe visualization.

    Returns:
        Dict[str, Any]: A dictionary where keys are country ISO codes (e.g., "NG", "GB")
                        and values contain country metadata and a list of stories.
                        Includes top-level metadata: last_updated timestamp.
    """
    # 1. Check Cache
    cached_data = cache.get(GLOBE_DATA_CACHE_KEY)
    if cached_data:
        logger.info("Serving globe data from cache")
        return cached_data

    logger.info("Cache miss. Fetching fresh globe data...")

    # Record fetch time for timestamp display
    fetch_time = datetime.now(timezone.utc)

    # 2. Setup Configuration Map
    feeds_config = current_app.config['RSS_FEEDS']
    # Map 'feed_name' -> config_dict for easy lookup later
    feed_config_map = {f['name']: f for f in feeds_config}

    # 3. Fetch Feeds
    reader = RSSReader(
        timeout=current_app.config['REQUEST_TIMEOUT'],
        max_articles=current_app.config['MAX_ARTICLES_PER_FEED']
    )

    # RSSReader.fetch_all_feeds takes a list of dicts with 'name' and 'url'
    # We can pass the whole config list as it contains those keys
    results = await reader.fetch_all_feeds(feeds_config)

    # 4. Aggregate & Transform
    globe_data = {}

    # Newest story per country, kept as datetimes while aggregating and
    # serialised below. The globe's beacon colour is driven by its age.
    newest_published: Dict[str, datetime] = {}

    # Countries mentioned in story text, keyed by ISO numeric to match the
    # TopoJSON the globe joins against. Carries links rather than stories:
    # the client already holds every story and resolves them by link, and
    # duplicating them here would roughly double the payload.
    mentions: Dict[str, Dict[str, Any]] = {}
    gazetteer = {g['iso_numeric']: g for g in load_gazetteer()}

    # Add metadata
    globe_data['_meta'] = {
        'last_updated': fetch_time.isoformat(),
        'total_countries': 0,
        'total_stories': 0
    }
    
    for result in results:
        if not result.success:
            continue
            
        feed_name = result.source
        config = feed_config_map.get(feed_name)
        
        if not config or 'country_iso' not in config:
            continue
            
        country_iso = config['country_iso']
        
        # Initialize country bucket if needed
        if country_iso not in globe_data:
            country_details = _get_country_details(country_iso)
            globe_data[country_iso] = {
                'id': country_iso,
                # The atlas keys countries by ISO numeric; this is what
                # lets the globe find a country's shape without guessing
                # from coordinates, which put Israel's drawer on the
                # Palestine polygon and Singapore's on Malaysia.
                'iso_numeric': country_details.get('iso_numeric'),
                'name': country_details['name'],
                'area_sq_km': country_details.get('area_sq_km'),
                'population': country_details.get('population'),
                'languages': country_details.get('languages', []),
                'lat': config['lat'],
                'lng': config['lng'],
                'story_count': 0,
                'breaking_count': 0,
                'newest_published': None,
                'stories': []
            }
        
        # Append stories
        # FeedResult.articles contains Article objects. We need to serialize them for JSON.
        for article in result.articles:
            # Calculate recency category
            published_utc = _to_utc(getattr(article, 'published_parsed', None))

            # Publishers do stamp entries ahead of real time — Punch Nigeria
            # currently does it on every entry, by up to an hour. Left alone,
            # that country's newest story sits permanently in the future and
            # its beacon never cools. Nothing can be published later than now.
            if published_utc and published_utc > fetch_time:
                published_utc = fetch_time

            recency = _calculate_recency(published_utc)

            if recency == 'breaking':
                globe_data[country_iso]['breaking_count'] += 1

            if published_utc and (
                country_iso not in newest_published
                or published_utc > newest_published[country_iso]
            ):
                newest_published[country_iso] = published_utc

            _record_mentions(article, mentions, gazetteer)

            globe_data[country_iso]['stories'].append({
                'title': article.title,
                'link': article.link,
                'source': article.source,
                'published': article.published,
                'summary': article.summary,
                'recency': recency  # Add recency category
            })
            
    globe_data['_mentions'] = mentions
    globe_data['_names'] = {
        iso: entry['display_name'] for iso, entry in gazetteer.items()
    }

    # 5. Final cleanups (counts, sorting, etc.)
    # Assembled above the cleanup pass on purpose: the loop and the country
    # count below both have to skip every underscore key, and putting them
    # here is what makes that filter load-bearing rather than decorative.
    total_stories = 0
    for iso, country_data in globe_data.items():
        if iso.startswith('_'):
            continue

        country_data['story_count'] = len(country_data['stories'])
        total_stories += country_data['story_count']

        if iso in newest_published:
            country_data['newest_published'] = newest_published[iso].isoformat()

        # Stories with recency 'breaking' come first, then 'recent', then 'old';
        # newest first within each group. Both keys sort descending under
        # reverse=True, so urgency is ranked high-to-low.
        country_data['stories'].sort(key=lambda s: (
            RECENCY_RANK.get(s['recency'], 0),
            s.get('published', '')
        ), reverse=True)

    # Update metadata totals
    if '_meta' in globe_data:
        globe_data['_meta']['total_countries'] = len(
            [k for k in globe_data.keys() if not k.startswith('_')]
        )
        globe_data['_meta']['total_stories'] = total_stories

        
    # 6. Cache the result
    # Cache duration: 5-10 minutes (300-600s). Config has CACHE_RSS_TIMEOUT (600s)
    timeout = current_app.config.get('CACHE_RSS_TIMEOUT', 600)
    cache.set(GLOBE_DATA_CACHE_KEY, globe_data, timeout=timeout)
    
    return globe_data

def _record_mentions(article, mentions: Dict[str, Any], gazetteer: Dict[str, Any]) -> None:
    """
    Add an article to the bucket of every country its text mentions.

    Args:
        article: Article being aggregated
        mentions: Accumulator keyed by ISO numeric, mutated in place
        gazetteer: Country entries keyed by ISO numeric

    The same link can arrive from several feeds — the three Guardian feeds
    overlap heavily — and is counted once per country. Counting it twice
    would stretch the choropleth's domain and list the headline twice in
    the drawer.
    """
    link = article.link
    if not link:
        return

    summary = sanitize_html(article.summary or '', strip=True)
    text = f"{article.title or ''} {summary}"

    for iso in tag(text):
        entry = mentions.setdefault(iso, {
            'atlas_name': gazetteer[iso]['atlas_name'],
            'count': 0,
            'links': [],
        })

        if link in entry['links']:
            continue

        entry['links'].append(link)
        entry['count'] += 1


def _get_country_details(iso_code: str) -> Dict[str, Any]:
    """Helper to map ISO codes to country metadata."""
    defaults = {
        'iso_numeric': None,
        'name': iso_code,
        'area_sq_km': None,
        'population': None,
        'languages': []
    }
    
    # Data source: roughly 2024 estimates
    data = {
        'NG': {
            'iso_numeric': '566',
            'name': 'Nigeria',
            'area_sq_km': 923768,
            'population': 223800000,
            'languages': ['English']
        },
        'GB': {
            'iso_numeric': '826',
            'name': 'United Kingdom',
            'area_sq_km': 242495,
            'population': 67700000,
            'languages': ['English']
        },
        'US': {
            'iso_numeric': '840',
            'name': 'United States',
            'area_sq_km': 9833520,
            'population': 334900000,
            'languages': ['English']
        },
        'QA': {
            'iso_numeric': '634',
            'name': 'Qatar',
            'area_sq_km': 11586,
            'population': 2700000,
            'languages': ['Arabic']
        },
        'CA': {
            'iso_numeric': '124',
            'name': 'Canada',
            'area_sq_km': 9984670,
            'population': 40000000,
            'languages': ['English', 'French']
        },
        'AU': {
            'iso_numeric': '036',
            'name': 'Australia',
            'area_sq_km': 7692024,
            'population': 26500000,
            'languages': ['English']
        },
        'KE': {
            'iso_numeric': '404',
            'name': 'Kenya',
            'area_sq_km': 580367,
            'population': 56000000,
            'languages': ['Swahili', 'English']
        },
        'IN': {
            'iso_numeric': '356',
            'name': 'India',
            'area_sq_km': 3287263,
            'population': 1428000000,
            'languages': ['Hindi', 'English']
        },
        'PK': {
            'iso_numeric': '586',
            'name': 'Pakistan',
            'area_sq_km': 881913,
            'population': 240000000,
            'languages': ['Urdu', 'English']
        },
        'SG': {
            'iso_numeric': '702',
            'name': 'Singapore',
            'area_sq_km': 728,
            'population': 5900000,
            'languages': ['English', 'Malay', 'Mandarin', 'Tamil']
        },
        'PH': {
            'iso_numeric': '608',
            'name': 'Philippines',
            'area_sq_km': 300000,
            'population': 117000000,
            'languages': ['Filipino', 'English']
        },
        'BD': {
            'iso_numeric': '050',
            'name': 'Bangladesh',
            'area_sq_km': 148460,
            'population': 173000000,
            'languages': ['Bengali']
        },
        'LK': {
            'iso_numeric': '144',
            'name': 'Sri Lanka',
            'area_sq_km': 65610,
            'population': 22000000,
            'languages': ['Sinhala', 'Tamil']
        },
        'AE': {
            'iso_numeric': '784',
            'name': 'United Arab Emirates',
            'area_sq_km': 83600,
            'population': 9500000,
            'languages': ['Arabic']
        },
        'KR': {
            'iso_numeric': '410',
            'name': 'South Korea',
            'area_sq_km': 100210,
            'population': 51700000,
            'languages': ['Korean']
        },
        'IL': {
            'iso_numeric': '376',
            'name': 'Israel',
            'area_sq_km': 22072,
            'population': 9700000,
            'languages': ['Hebrew']
        },
        'GH': {
            'iso_numeric': '288',
            'name': 'Ghana',
            'area_sq_km': 238535,
            'population': 34000000,
            'languages': ['English']
        },
        'TH': {
            'iso_numeric': '764',
            'name': 'Thailand',
            'area_sq_km': 513120,
            'population': 71800000,
            'languages': ['Thai']
        }
    }
    
    return data.get(iso_code, defaults)


def _to_utc(published_date: datetime) -> datetime:
    """
    Normalise a parsed feed date to an aware UTC datetime.

    Feeds are not required to carry an offset, and dateutil returns a naive
    datetime when one is missing. Comparing that against an aware 'now'
    raises TypeError, which previously failed the whole aggregation. A
    missing offset is read as UTC, which is the convention RSS dates follow
    when they omit one.

    Args:
        published_date: Parsed publication date, or None

    Returns:
        datetime: Aware UTC datetime, or None if there was no date
    """
    if not published_date:
        return None

    if published_date.tzinfo is None:
        return published_date.replace(tzinfo=timezone.utc)

    return published_date.astimezone(timezone.utc)


def _calculate_recency(published_date: datetime) -> str:
    """
    Calculate story recency category based on publication date.

    Args:
        published_date: datetime object of when the story was published

    Returns:
        str: Recency category - 'breaking' (<1h), 'recent' (<24h), or 'old' (>24h)
    """
    if not published_date:
        return 'old'

    now = datetime.now(timezone.utc)
    time_diff = now - published_date

    # Breaking: Less than 1 hour old
    if time_diff.total_seconds() < 3600:
        return 'breaking'

    # Recent: Less than 24 hours old
    if time_diff.total_seconds() < 86400:
        return 'recent'

    # Old: 24 hours or more
    return 'old'
