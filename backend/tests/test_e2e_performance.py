"""
End-to-end performance tests for PulsePoint application.
Tests application functionality after performance optimizations.

These tests drive a real browser against a running instance. Both are
environment preconditions rather than things the suite provides, so the
tests skip when either the server or the Playwright browsers are absent.

    python wsgi.py                  # serves on :8000, set PULSEPOINT_E2E_URL
    playwright install chromium
"""
import os
import re

import pytest
import pytest_asyncio
import asyncio
import time
from playwright.async_api import async_playwright, expect
from playwright.async_api import Error as PlaywrightError
import requests
import json


BASE_URL = os.getenv('PULSEPOINT_E2E_URL', 'http://localhost:5000')

# Playwright pins a chromium revision and skips when that exact build is
# absent, even on a machine with a perfectly good one. Point this at a
# browser binary to use it instead, the same way PULSEPOINT_E2E_URL points
# at a server.
CHROME_PATH = os.getenv('PULSEPOINT_CHROME_PATH')

# A second instance, run with FLASK_ENV=production so Talisman sends the
# real policy. The dev server at BASE_URL sends no security headers at all,
# so it cannot answer whether the pages survive them. Start one with:
#
#   cd backend && FLASK_ENV=production SECRET_KEY=x CACHE_TYPE=SimpleCache \
#       TALISMAN_FORCE_HTTPS=true python -c \
#       "from wsgi import app; app.run(port=5001)"
PROD_URL = os.getenv('PULSEPOINT_PROD_URL', 'http://127.0.0.1:5001')


@pytest.fixture(scope="session")
def base_url():
    """Base URL for application testing; skips if nothing is serving there."""
    try:
        requests.get(f"{BASE_URL}/api/health", timeout=2)
    except requests.RequestException as exc:
        pytest.skip(f"No PulsePoint instance at {BASE_URL} ({type(exc).__name__})")
    return BASE_URL


@pytest.fixture(scope="session")
def prod_url():
    """A production-mode instance; skips if nothing is serving there."""
    try:
        requests.get(f"{PROD_URL}/api/health",
                     headers={'X-Forwarded-Proto': 'https'},
                     timeout=2, allow_redirects=False)
    except requests.RequestException as exc:
        pytest.skip(f"No production-mode instance at {PROD_URL} "
                    f"({type(exc).__name__})")
    return PROD_URL


@pytest_asyncio.fixture
async def browser_context():
    """
    Create browser context for testing.

    Function-scoped deliberately: Playwright objects belong to the event loop
    that created them, and pytest-asyncio gives each test its own loop, so a
    session-scoped context cannot be shared across tests.
    """
    async with async_playwright() as p:
        launch_kwargs = {'headless': True}
        if CHROME_PATH:
            launch_kwargs['executable_path'] = CHROME_PATH

        try:
            browser = await p.chromium.launch(**launch_kwargs)
        except PlaywrightError as exc:
            pytest.skip(f"Playwright browser unavailable ({exc})")

        context = await browser.new_context(
            viewport={'width': 1280, 'height': 720},
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        )
        yield context
        await browser.close()


@pytest_asyncio.fixture
async def page(browser_context):
    """Create fresh page for each test."""
    page = await browser_context.new_page()
    yield page
    await page.close()


class TestPulsePointE2E:
    """Comprehensive E2E tests for PulsePoint performance optimizations."""

    async def test_homepage_loads_successfully(self, page: "Page", base_url: str):
        """Test that homepage loads without errors."""
        # Navigate to homepage
        response = await page.goto(base_url, wait_until="networkidle")

        # Check page loaded successfully
        assert response.status == 200

        # Check title contains PulsePoint
        await expect(page).to_have_title("PulsePoint - News Feed")

        # Check main elements are present
        await expect(page.locator(".header")).to_be_visible()
        await expect(page.locator(".header-title")).to_contain_text("PulsePoint")
        await expect(page.locator(".header-subtitle")).to_contain_text("Your Streamlined News Pulse")

    async def test_news_articles_display(self, page: "Page", base_url: str):
        """Test that news articles are displayed correctly."""
        await page.goto(base_url, wait_until="networkidle")

        # Wait for news container to load
        await expect(page.locator(".news-container")).to_be_visible()

        # Check for news cards (should have some articles)
        news_cards = page.locator(".news-card")
        await expect(news_cards.first).to_be_visible()

        # Check card structure
        first_card = news_cards.first
        await expect(first_card.locator(".news-source")).to_be_visible()
        await expect(first_card.locator(".news-title")).to_be_visible()
        await expect(first_card.locator(".news-summary")).to_be_visible()

        # Check that articles have links
        article_link = first_card.locator(".news-title a")
        await expect(article_link).to_have_attribute("href")

    async def test_responsive_design_mobile(self, page: "Page", base_url: str):
        """Test responsive design on mobile viewport."""
        # Set mobile viewport
        await page.set_viewport_size({"width": 375, "height": 667})

        await page.goto(base_url, wait_until="networkidle")

        # Check mobile layout
        await expect(page.locator(".header")).to_be_visible()
        await expect(page.locator(".news-container")).to_be_visible()

        # Check news cards stack properly on mobile
        news_cards = page.locator(".news-card")
        if await news_cards.count() > 0:
            await expect(news_cards.first).to_be_visible()

    async def test_responsive_design_tablet(self, page: "Page", base_url: str):
        """Test responsive design on tablet viewport."""
        # Set tablet viewport
        await page.set_viewport_size({"width": 768, "height": 1024})

        await page.goto(base_url, wait_until="networkidle")

        # Check tablet layout
        await expect(page.locator(".header")).to_be_visible()
        await expect(page.locator(".news-container")).to_be_visible()

    async def test_performance_optimizations_headers(self, page: "Page", base_url: str):
        """Test that performance headers are present."""
        response = await page.goto(base_url)

        # Check for compression headers
        headers = response.headers

        # Check for cache-control header
        assert "cache-control" in headers.lower()

        # Check for vary header (indicating compression support)
        assert "vary" in headers.lower()

    async def test_api_health_endpoint(self, base_url: str):
        """Test that health check API endpoint works."""
        response = requests.get(f"{base_url}/api/health", timeout=10)

        assert response.status_code == 200

        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "PulsePoint"

    async def test_api_news_endpoint(self, base_url: str):
        """Test that news API endpoint works."""
        response = requests.get(f"{base_url}/api/news", timeout=15)

        assert response.status_code == 200

        data = response.json()
        assert data["success"] is True
        assert "articles" in data
        assert "count" in data

    async def test_api_performance_endpoint(self, base_url: str):
        """Test that performance monitoring endpoint works."""
        token = os.getenv('PULSEPOINT_METRICS_TOKEN')
        if not token:
            pytest.skip('PULSEPOINT_METRICS_TOKEN unset; /api/performance is internal-only')

        response = requests.get(f"{base_url}/api/performance", timeout=10,
                                headers={'X-Metrics-Token': token})

        assert response.status_code == 200

        data = response.json()
        assert data["success"] is True
        assert "metrics" in data
        assert "system" in data["metrics"]
        assert "performance_features" in data["metrics"]

    async def test_page_load_performance(self, page: "Page", base_url: str):
        """Test basic page load performance metrics."""
        start_time = time.time()

        response = await page.goto(base_url, wait_until="networkidle")

        load_time = time.time() - start_time

        # Page should load within reasonable time (10 seconds)
        assert load_time < 10.0, f"Page took too long to load: {load_time:.2f}s"

        # Check response is successful
        assert response.status == 200

    async def test_resource_hints_present(self, page: "Page", base_url: str):
        """Test that resource hints are present in HTML."""
        await page.goto(base_url, wait_until="networkidle")

        # Check for preconnect links
        preconnect_links = page.locator("link[rel='preconnect']")
        await expect(preconnect_links.first).to_be_visible()

        # Check for dns-prefetch links
        dns_prefetch_links = page.locator("link[rel='dns-prefetch']")
        await expect(dns_prefetch_links.first).to_be_visible()

    async def test_critical_css_inlined(self, page: "Page", base_url: str):
        """Test that critical CSS is inlined in the HTML."""
        await page.goto(base_url, wait_until="networkidle")

        # Check for inline style tag containing critical CSS
        inline_styles = page.locator("style")
        critical_style_present = False

        for i in range(await inline_styles.count()):
            style_content = await inline_styles.nth(i).inner_text()
            if "--color-bg" in style_content and ".header" in style_content:
                critical_style_present = True
                break

        assert critical_style_present, "Critical CSS not found inlined"

    async def test_async_css_loading(self, page: "Page", base_url: str):
        """Test that non-critical CSS is loaded asynchronously."""
        response = await page.goto(base_url, wait_until="networkidle")

        # Check that minified CSS is referenced
        content = await page.content()
        assert "style.min.css" in content, "Minified CSS not referenced"

    async def test_bootstrap_optimized_loading(self, page: "Page", base_url: str):
        """Test that Bootstrap JS is loaded with defer attribute."""
        await page.goto(base_url, wait_until="networkidle")

        # Check for Bootstrap script with defer
        bootstrap_script = page.locator("script[src*='bootstrap'][defer]")
        await expect(bootstrap_script).to_be_visible()

    async def test_error_handling_no_rss_failure(self, page: "Page", base_url: str):
        """Test that page handles RSS feed failures gracefully."""
        # This test checks that the page doesn't crash if RSS feeds fail
        await page.goto(base_url, wait_until="networkidle")

        # Page should still load basic structure even if feeds fail
        await expect(page.locator(".header")).to_be_visible()
        await expect(page.locator(".footer")).to_be_visible()

    async def test_javascript_functionality(self, page: "Page", base_url: str):
        """Test that JavaScript functionality works correctly."""
        await page.goto(base_url, wait_until="networkidle")

        # Test that performance monitoring script loads
        performance_script_present = False

        scripts = page.locator("script")
        for i in range(await scripts.count()):
            script_content = await scripts.nth(i).inner_text()
            if "performance" in script_content.lower() and "metrics" in script_content.lower():
                performance_script_present = True
                break

        assert performance_script_present, "Performance monitoring script not found"

    async def test_accessibility_basic(self, page: "Page", base_url: str):
        """Test basic accessibility features."""
        await page.goto(base_url, wait_until="networkidle")

        # Check for proper heading structure
        await expect(page.locator("h1")).to_be_visible()

        # Check for alt text on images (if any)
        # Note: This is a basic check, enhance as needed

        # Check for focus management
        await page.keyboard.press("Tab")
        # Should focus on interactive elements

    async def test_multiple_page_loads(self, page: "Page", base_url: str):
        """Test multiple page loads to check caching."""
        # First load
        start_time = time.time()
        response1 = await page.goto(base_url, wait_until="networkidle")
        first_load_time = time.time() - start_time

        # Second load (should be faster due to caching)
        start_time = time.time()
        response2 = await page.goto(base_url, wait_until="networkidle")
        second_load_time = time.time() - start_time

        # Both should be successful
        assert response1.status == 200
        assert response2.status == 200

        # Second load should be equal or faster (allowing some variance)
        assert second_load_time <= first_load_time + 2.0, "Caching may not be working properly"


@pytest.mark.asyncio
class TestPerformanceIntegration:
    """Integration tests for performance features."""

    async def test_core_web_vitals_tracking(self, page: "Page", base_url: str):
        """Test that Core Web Vitals tracking is implemented."""
        await page.goto(base_url, wait_until="networkidle")

        # Wait for performance monitoring to potentially send data
        await page.wait_for_timeout(2000)

        # Check that performance monitoring functions are available
        performance_functions = await page.evaluate("""
            () => {
                // Check if performance monitoring script loaded
                const scripts = Array.from(document.scripts);
                return scripts.some(script =>
                    script.textContent &&
                    script.textContent.includes('performance')
                );
            }
        """)

        assert performance_functions, "Performance monitoring not properly implemented"

    async def test_error_page_not_found(self, page: "Page", base_url: str):
        """Test 404 error handling."""
        response = await page.goto(f"{base_url}/nonexistent-page", wait_until="networkidle")

        # Should return 404 or handle gracefully
        assert response.status in [404, 500]  # Depending on error handling setup

@pytest.mark.asyncio
class TestGlobeCountryNames:
    """Country labels come from the gazetteer the server ships, not a
    hardcoded table in globe.js that disagreed with the atlas."""

    async def test_hovering_a_country_labels_it_from_the_gazetteer(
        self, page: "Page", base_url: str
    ):
        """624 is Guinea-Bissau. globe.js's COUNTRY_NAMES said Timor-Leste,
        so this country was mislabelled on hover."""
        await page.goto(base_url, wait_until="networkidle")
        await page.wait_for_selector('path.country', state='attached', timeout=30000)

        await page.evaluate("""
            () => {
                const path = [...document.querySelectorAll('path.country')]
                    .find(p => p.__data__ && p.__data__.id === '624');
                if (!path) throw new Error('country 624 not rendered');
                path.dispatchEvent(new MouseEvent('mouseover', {
                    bubbles: true, clientX: 600, clientY: 400
                }));
            }
        """)

        label = await page.inner_text('#globe-tooltip')
        assert label.strip() == 'Guinea-Bissau'


@pytest.mark.asyncio
class TestGlobeCoverageView:
    """The second globe view: countries filled by how often stories mention
    them, rather than beacons at the feeds' own coordinates."""

    async def _load(self, page, base_url):
        await page.goto(base_url, wait_until="networkidle")
        await page.wait_for_selector('path.country', state='attached', timeout=30000)

    @staticmethod
    def _mentions(base_url):
        payload = requests.get(f"{base_url}/api/globe-data", timeout=30).json()
        return payload['_mentions']

    FILL_OF = """
        (iso) => [...document.querySelectorAll('path.country')]
            .find(p => p.__data__ && p.__data__.id === iso)
            ?.getAttribute('fill')
    """

    async def test_toggling_to_coverage_fills_countries_and_hides_beacons(
        self, page: "Page", base_url: str
    ):
        await self._load(page, base_url)
        await page.click('#view-coverage')

        assert await page.get_attribute('#globe-container', 'data-view') == 'coverage'

        beacons_shown = await page.evaluate(
            "() => getComputedStyle(document.querySelector('.beacon-group')).display"
        )
        assert beacons_shown == 'none'

        filled = await page.evaluate("""
            () => [...document.querySelectorAll('path.country')]
                .filter(p => p.getAttribute('fill') !== '#334155').length
        """)
        assert filled >= 20, f'only {filled} countries filled'

    async def test_fill_tracks_mention_count(self, page: "Page", base_url: str):
        await self._load(page, base_url)
        await page.click('#view-coverage')

        ranked = sorted(self._mentions(base_url).items(),
                        key=lambda kv: kv[1]['count'], reverse=True)
        top = await page.evaluate(self.FILL_OF, ranked[0][0])
        bottom = await page.evaluate(self.FILL_OF, ranked[-1][0])

        assert top and bottom
        assert top != bottom, f'both {top} for {ranked[0][1]["count"]} vs {ranked[-1][1]["count"]} mentions'

    async def test_the_coverage_legend_says_whose_attention_this_is(
        self, page: "Page", base_url: str
    ):
        """Anti-goal: the map must not read as 'where news is happening'."""
        await self._load(page, base_url)
        await page.click('#view-coverage')

        caption = await page.inner_text('#legend-caption')
        assert caption.strip() == 'Where your sources are looking'

    async def test_the_stats_chip_reports_how_many_stories_were_placed(
        self, page: "Page", base_url: str
    ):
        """Anti-goal: counts are mentions, and the unplaced share is visible."""
        await self._load(page, base_url)
        await page.click('#view-coverage')

        stats = await page.inner_text('#globe-stats')
        assert re.search(r'\d+ countries mentioned .+ \d+ of \d+ stories placed', stats)

    async def test_hovering_a_filled_country_shows_its_mention_count(
        self, page: "Page", base_url: str
    ):
        await self._load(page, base_url)
        await page.click('#view-coverage')

        iso = next(iter(self._mentions(base_url)))
        tooltip = await page.evaluate("""
            (iso) => {
                const path = [...document.querySelectorAll('path.country')]
                    .find(p => p.__data__ && p.__data__.id === iso);
                path.dispatchEvent(new MouseEvent('mouseover', {
                    bubbles: true, clientX: 600, clientY: 400
                }));
                return document.getElementById('globe-tooltip').innerText;
            }
        """, iso)
        assert 'mention' in tooltip.lower()

    async def test_the_chosen_view_survives_a_reload(self, page: "Page", base_url: str):
        await self._load(page, base_url)
        await page.click('#view-coverage')
        await self._load(page, base_url)

        assert await page.get_attribute('#globe-container', 'data-view') == 'coverage'

    async def test_coverage_falls_back_to_sources_with_an_empty_mentions_map(
        self, page: "Page", base_url: str
    ):
        """A stale service-worker payload is the likely cause. Falling back
        beats rendering a globe with nothing on it and no explanation."""
        await page.add_init_script(
            "localStorage.setItem('pulsepoint-globe-view', 'coverage')"
        )

        async def strip_mentions(route):
            response = await route.fetch()
            payload = await response.json()
            payload['_mentions'] = {}
            await route.fulfill(json=payload)

        await page.route('**/api/globe-data', strip_mentions)
        await self._load(page, base_url)

        assert await page.get_attribute('#globe-container', 'data-view') == 'sources'


@pytest.mark.asyncio
class TestGlobeCoverageDrawer:
    """Clicking a filled country lists what was written about it."""

    async def _coverage(self, page, base_url):
        await page.goto(base_url, wait_until="networkidle")
        await page.wait_for_selector('path.country', state='attached', timeout=30000)
        await page.click('#view-coverage')

    @staticmethod
    def _busiest(base_url):
        mentions = requests.get(
            f"{base_url}/api/globe-data", timeout=30
        ).json()['_mentions']
        return max(mentions.items(), key=lambda kv: kv[1]['count'])

    CLICK = """
        (iso) => {
            const path = [...document.querySelectorAll('path.country')]
                .find(p => p.__data__ && p.__data__.id === iso);
            if (!path) throw new Error('country ' + iso + ' not rendered');
            path.dispatchEvent(new MouseEvent('click', {bubbles: true}));
        }
    """

    async def test_clicking_a_filled_country_opens_its_stories(
        self, page: "Page", base_url: str
    ):
        iso, record = self._busiest(base_url)
        await self._coverage(page, base_url)
        await page.evaluate(self.CLICK, iso)

        await page.wait_for_selector('#sideDrawer.active', timeout=15000)
        cards = page.locator('#drawerContent .drawer-card')
        assert await cards.count() == record['count']

        # Counting nodes is not enough: .drawer-card starts at opacity 0 and
        # only the entrance class brings it in, so a drawer can be full and
        # blank at the same time. to_be_visible() does not read opacity.
        # The entrance animation starts at opacity 0, so poll rather than
        # read once: a card that never arrives and one mid-fade look the
        # same at t=0.
        await page.wait_for_function(
            "() => getComputedStyle(document.querySelector("
            "'#drawerContent .drawer-card')).opacity > 0.9",
            timeout=5000,
        )

    async def test_the_drawer_names_the_country_not_the_publisher(
        self, page: "Page", base_url: str
    ):
        iso, _ = self._busiest(base_url)
        names = requests.get(f"{base_url}/api/globe-data", timeout=30).json()['_names']

        await self._coverage(page, base_url)
        await page.evaluate(self.CLICK, iso)
        await page.wait_for_selector('#sideDrawer.active', timeout=15000)

        assert names[iso] in await page.inner_text('#drawerTitle')

    async def test_stories_are_grouped_by_source(self, page: "Page", base_url: str):
        """Which outlets covered this, and how much, is the point of the view."""
        iso, _ = self._busiest(base_url)
        await self._coverage(page, base_url)
        await page.evaluate(self.CLICK, iso)
        await page.wait_for_selector('#sideDrawer.active', timeout=15000)

        groups = await page.locator('#drawerContent .drawer-source-group').count()
        assert groups >= 1
        assert await page.locator('.drawer-source-count').first.is_visible()

    async def test_the_announcement_says_mentioning_not_from(
        self, page: "Page", base_url: str
    ):
        """These stories were not published there; they are about there."""
        iso, _ = self._busiest(base_url)
        await self._coverage(page, base_url)
        await page.evaluate(self.CLICK, iso)
        await page.wait_for_selector('#sideDrawer.active', timeout=15000)

        announcement = await page.inner_text('#globe-announcer')
        assert 'mentioning' in announcement

    async def test_clicking_an_unmentioned_country_opens_nothing(
        self, page: "Page", base_url: str
    ):
        mentions = requests.get(
            f"{base_url}/api/globe-data", timeout=30
        ).json()['_mentions']
        unmentioned = await self._first_unmentioned(set(mentions))

        await self._coverage(page, base_url)
        await page.evaluate(self.CLICK, unmentioned)

        assert 'active' not in (
            await page.get_attribute('#sideDrawer', 'class') or ''
        )

    async def _first_unmentioned(self, mentioned):
        import json as _json
        from pathlib import Path
        path = Path(__file__).parents[1] / 'data' / 'gazetteer.json'
        for entry in _json.loads(path.read_text()):
            if entry['iso_numeric'] not in mentioned:
                return entry['iso_numeric']
        raise AssertionError('every country was mentioned')

    async def test_a_mentioned_country_missing_from_the_atlas_is_ignored(
        self, page: "Page", base_url: str
    ):
        """countries-110m has no polygon for microstates, and atlas versions
        drift. An id with no feature must not break the view."""
        async def inject_phantom(route):
            response = await route.fetch()
            payload = await response.json()
            payload['_mentions']['999'] = {
                'atlas_name': 'Nowhere', 'count': 3,
                'links': ['http://example.com/a'],
            }
            await route.fulfill(json=payload)

        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        await page.route('**/api/globe-data', inject_phantom)
        await self._coverage(page, base_url)

        assert await page.get_attribute('#globe-container', 'data-view') == 'coverage'
        assert errors == []


@pytest.mark.asyncio
class TestGlobeCoverageAccessibility:
    """Coverage meets the standard the rest of the globe already sets:
    every interaction here is reachable without a mouse."""

    async def _coverage(self, page, base_url):
        await page.goto(base_url, wait_until="networkidle")
        await page.wait_for_selector('path.country', state='attached', timeout=30000)
        await page.click('#view-coverage')

    async def test_mentioned_countries_are_focusable_and_others_are_not(
        self, page: "Page", base_url: str
    ):
        mentions = requests.get(
            f"{base_url}/api/globe-data", timeout=30
        ).json()['_mentions']
        await self._coverage(page, base_url)

        counts = await page.evaluate("""
            () => {
                const paths = [...document.querySelectorAll('path.country')];
                return {
                    focusable: paths.filter(p => p.getAttribute('tabindex') === '0').length,
                    labelled: paths.filter(p => p.getAttribute('aria-label')).length,
                };
            }
        """)
        assert counts['focusable'] == len(mentions)
        assert counts['labelled'] == len(mentions)

    async def test_countries_stop_being_focusable_back_in_sources(
        self, page: "Page", base_url: str
    ):
        """A tab stop per country would be noise in a view that has none."""
        await self._coverage(page, base_url)
        await page.click('#view-sources')

        focusable = await page.evaluate(
            "() => [...document.querySelectorAll('path.country')]"
            ".filter(p => p.getAttribute('tabindex') === '0').length"
        )
        assert focusable == 0

    async def test_enter_on_a_focused_country_opens_its_drawer(
        self, page: "Page", base_url: str
    ):
        mentions = requests.get(
            f"{base_url}/api/globe-data", timeout=30
        ).json()['_mentions']
        iso = max(mentions.items(), key=lambda kv: kv[1]['count'])[0]

        await self._coverage(page, base_url)
        await page.evaluate("""
            (iso) => [...document.querySelectorAll('path.country')]
                .find(p => p.__data__ && p.__data__.id === iso).focus()
        """, iso)
        await page.keyboard.press('Enter')

        await page.wait_for_selector('#sideDrawer.active', timeout=15000)

    async def test_enter_on_the_globe_opens_the_most_mentioned_country(
        self, page: "Page", base_url: str
    ):
        """In Sources this opens the busiest feed country. In Coverage it
        must follow the view, not the feed list."""
        payload = requests.get(f"{base_url}/api/globe-data", timeout=30).json()
        names = payload['_names']

        await self._coverage(page, base_url)
        await page.focus('#globe-container')
        await page.keyboard.press('Enter')
        await page.wait_for_selector('#sideDrawer.active', timeout=15000)

        title = await page.inner_text('#drawerTitle')
        assert any(
            names[iso] in title for iso in payload['_mentions']
        ), f'drawer opened on something unmentioned: {title}'

        # The busiest feed country is also a mentioned one, so the title
        # alone cannot tell the two drawers apart. Source grouping is
        # structure only the coverage drawer builds.
        assert await page.locator('#drawerContent .drawer-source-group').count() > 0

    async def test_switching_view_is_announced(self, page: "Page", base_url: str):
        await self._coverage(page, base_url)

        announcement = await page.inner_text('#globe-announcer')
        assert 'coverage' in announcement.lower()

    async def test_the_help_overlay_covers_the_toggle(
        self, page: "Page", base_url: str
    ):
        await page.goto(base_url, wait_until="networkidle")
        await page.wait_for_selector('path.country', state='attached', timeout=30000)
        await page.click('#keyboard-help-button')
        await page.wait_for_selector('#keyboard-help.active', timeout=5000)

        help_text = await page.inner_text('#keyboard-help')
        assert 'coverage' in help_text.lower()


@pytest.mark.asyncio
class TestGlobeConsoleIsClean:
    """A swallowed error is how the globe hid a temporal-dead-zone
    ReferenceError on every page load until 2e9abee."""

    async def test_both_views_load_without_console_errors(
        self, page: "Page", base_url: str
    ):
        problems = []
        page.on('console', lambda m: problems.append(('console', m.text))
                if m.type == 'error' else None)
        page.on('pageerror', lambda e: problems.append(('pageerror', str(e))))

        await page.goto(base_url, wait_until="networkidle")
        await page.wait_for_selector('path.country', state='attached', timeout=30000)
        await page.click('#view-coverage')
        await page.wait_for_timeout(1500)
        await page.click('#view-sources')
        await page.wait_for_timeout(1500)

        assert problems == []


@pytest.mark.asyncio
class TestDrawerEscaping:
    """Story text is third-party: it comes from whatever the feeds serve."""

    async def test_a_quote_in_a_title_cannot_break_out_of_an_attribute(
        self, page: "Page", base_url: str
    ):
        """bleach.clean(tags=[]) leaves a double quote intact server-side,
        and the card interpolates titles into data-title="...". Without
        escaping the quote, a feed can add its own attributes."""
        payload = requests.get(f"{base_url}/api/globe-data", timeout=30).json()
        iso, record = max(
            payload['_mentions'].items(), key=lambda kv: kv[1]['count']
        )
        target = record['links'][0]
        evil = 'Breaking" onmouseover="window.__pwned=1'

        async def inject(route):
            response = await route.fetch()
            body = await response.json()
            for key, country in body.items():
                if key.startswith('_'):
                    continue
                for story in country['stories']:
                    if story['link'] == target:
                        story['title'] = evil
            await route.fulfill(json=body)

        await page.route('**/api/globe-data', inject)
        await page.goto(base_url, wait_until="networkidle")
        await page.wait_for_selector('path.country', state='attached', timeout=30000)
        await page.click('#view-coverage')
        await page.evaluate("""
            (iso) => [...document.querySelectorAll('path.country')]
                .find(p => p.__data__ && p.__data__.id === iso)
                .dispatchEvent(new MouseEvent('click', {bubbles: true}))
        """, iso)
        await page.wait_for_selector('#sideDrawer.active', timeout=15000)

        injected = await page.evaluate(
            "() => document.querySelectorAll('#drawerContent [onmouseover]').length"
        )
        assert injected == 0, 'a feed title injected an event handler'

        # And the title must survive intact rather than being truncated at
        # the quote.
        assert await page.evaluate(
            "(t) => !!document.querySelector(`#drawerContent [data-title]`)"
            " && [...document.querySelectorAll('#drawerContent [data-title]')]"
            ".some(el => el.getAttribute('data-title') === t)", evil
        ), 'title did not survive escaping intact'



@pytest.mark.asyncio
class TestCoverageUnavailable:
    """With nothing to draw, Coverage falls back to Sources. A control
    that silently does nothing is worse than one that says why."""

    async def _empty_mentions(self, page, base_url):
        async def strip(route):
            response = await route.fetch()
            payload = await response.json()
            payload['_mentions'] = {}
            await route.fulfill(json=payload)

        await page.route('**/api/globe-data', strip)
        await page.goto(base_url, wait_until="networkidle")
        await page.wait_for_selector('path.country', state='attached', timeout=30000)

    async def test_the_coverage_button_says_why_it_is_unavailable(
        self, page: "Page", base_url: str
    ):
        await self._empty_mentions(page, base_url)

        assert await page.is_disabled('#view-coverage')
        assert 'mention' in (
            await page.get_attribute('#view-coverage', 'title') or ''
        ).lower()

    async def test_sources_stays_usable(self, page: "Page", base_url: str):
        await self._empty_mentions(page, base_url)

        assert await page.get_attribute('#globe-container', 'data-view') == 'sources'
        assert not await page.is_disabled('#view-sources')



@pytest.mark.asyncio
class TestServiceWorkerFreshness:
    """The offline cache must not hold the news hostage.

    sw.js answered same-origin requests from cache first with no
    revalidation, and base.html registers it at scope '/', so one visit to
    /feed was enough for the globe's page and its stories to come from
    that cache indefinitely.
    """

    MARKER = 7654321

    async def _with_worker(self, page, base_url):
        """Register the worker and wait until it controls the page."""
        await page.goto(f"{base_url}/feed", wait_until="networkidle")
        await page.evaluate("() => navigator.serviceWorker.ready")
        await page.goto(f"{base_url}/feed", wait_until="networkidle")
        await page.wait_for_function(
            "() => !!navigator.serviceWorker.controller", timeout=30000
        )

    async def test_the_landing_page_registers_the_worker(
        self, page: "Page", base_url: str
    ):
        """/ is the landing page and the manifest's start_url, but the
        registration lived in a script only base.html loads — so a visitor
        who never opened /feed got none of the offline behaviour, and an
        installed app might never register at all."""
        await page.goto(base_url, wait_until="networkidle")

        registered = await page.evaluate("""async () => Promise.race([
            navigator.serviceWorker.ready.then(() => true),
            new Promise(done => setTimeout(() => done(false), 8000)),
        ])""")

        assert registered, 'the landing page registered no service worker'

    async def test_repeat_api_requests_reach_the_server(
        self, page: "Page", base_url: str
    ):
        """Two requests a second apart return the same Date header only if
        the second never left the browser.

        The worker's own fetch is invisible to Playwright — it raises no
        request event and route interception does not see it — so the
        response header is the signal available from the page. Verified to
        discriminate: identical under the old cache-first worker, different
        under this one.
        """
        await self._with_worker(page, base_url)

        first, second = await page.evaluate("""async () => {
            const a = await fetch('/api/health').then(r => r.headers.get('date'));
            await new Promise(r => setTimeout(r, 1600));
            const b = await fetch('/api/health').then(r => r.headers.get('date'));
            return [a, b];
        }""")

        assert first != second, f'the worker answered from cache: {first}'

    async def test_static_assets_still_come_from_cache(
        self, page: "Page", base_url: str
    ):
        """The other half: this must not become 'no caching at all'.

        Same Date-header signal as above, read the other way round — a
        static asset served from CacheStorage carries the header it was
        stored with. An earlier version of this test watched for route
        interceptions, which a service worker's fetch never triggers, so
        it passed against a worker that fetched this file every time.
        """
        await self._with_worker(page, base_url)
        await page.goto(base_url, wait_until="networkidle")

        first, second = await page.evaluate("""async () => {
            const a = await fetch('/static/js/globe.js').then(r => r.headers.get('date'));
            await new Promise(r => setTimeout(r, 1600));
            const b = await fetch('/static/js/globe.js').then(r => r.headers.get('date'));
            return [a, b];
        }""")

        assert first == second, f'static asset left the cache: {first} then {second}'

    async def test_the_globe_renders_with_the_server_gone(self, browser_context):
        """Prove the offline fallback by taking the network away for real.

        Playwright's offline mode does not reach a service worker's own
        fetch: a worker with its cache fallback deleted still passed the
        earlier version of this test while the server logged the requests.
        So this one runs its own instance and kills it.
        """
        import socket
        import subprocess
        import sys
        import time
        from pathlib import Path

        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]

        base = f'http://127.0.0.1:{port}'
        # use_reloader=False matters: with it, Flask forks a child that
        # keeps serving after the parent is killed, and the "offline" half
        # of this test silently runs against a live server.
        server = subprocess.Popen(
            [sys.executable, '-c',
             "from wsgi import app; "
             f"app.run(host='127.0.0.1', port={port}, "
             "debug=False, use_reloader=False)"],
            cwd=str(Path(__file__).parents[1]),
            env={**os.environ, 'FLASK_ENV': 'development'},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        page = None
        try:
            for _ in range(60):
                try:
                    requests.get(f'{base}/api/health', timeout=1)
                    break
                except requests.RequestException:
                    time.sleep(0.5)
            else:
                pytest.fail(f'test server never came up on {port}')

            page = await browser_context.new_page()

            # Prime: register the worker, then load the globe so its page
            # and its data are both in the cache.
            await page.goto(f'{base}/feed', wait_until="networkidle")
            await page.evaluate("() => navigator.serviceWorker.ready")
            await page.goto(f'{base}/feed', wait_until="networkidle")
            await page.wait_for_function(
                "() => !!navigator.serviceWorker.controller", timeout=30000
            )
            await page.goto(base, wait_until="networkidle")
            await page.wait_for_selector('path.country', state='attached',
                                         timeout=30000)

            server.kill()
            server.wait(timeout=10)

            # Confirm it is really gone before claiming anything about
            # offline behaviour.
            with pytest.raises(requests.RequestException):
                requests.get(f'{base}/api/health', timeout=2)

            # HTML is served public, max-age=300, so without this the
            # reload comes from the browser's own HTTP cache and proves
            # nothing about the worker. CacheStorage is untouched by it.
            cdp = await browser_context.new_cdp_session(page)
            await cdp.send('Network.clearBrowserCache')
            await cdp.detach()

            await page.goto(base, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_selector('path.country', state='attached',
                                         timeout=30000)

            # #globe-container is in the HTML even on the error state, so
            # count what only a working globe produces.
            countries = await page.locator('path.country').count()
            assert countries > 100, f'only {countries} countries offline'
        finally:
            if page is not None:
                await page.close()
            if server.poll() is None:
                server.kill()
                server.wait(timeout=10)


@pytest.mark.asyncio
class TestPagesSurviveTheProductionPolicy:
    """The policy and the pages have to work at the same time.

    Before the delivery layer was fixed this failed on six counts: d3 and
    topojson from other origins, the Inter stylesheet, five inline script
    blocks, four inline handlers, and inline styles. The globe rendered
    nothing — d3 undefined, no SVG, zero countries.
    """

    @pytest.mark.parametrize('path', ['/', '/feed'])
    async def test_the_page_loads_clean_under_the_policy(
        self, browser_context, prod_url: str, path: str
    ):
        page = await browser_context.new_page()
        # Talisman redirects to https without this; nginx sets it in
        # production.
        await page.set_extra_http_headers({'X-Forwarded-Proto': 'https'})

        # Talisman redirects http to https, and the service worker
        # machinery does not carry the X-Forwarded-Proto header this
        # harness uses to pretend the connection is already secure. In
        # production it genuinely is, so this one is the harness talking.
        harness_noise = 'The script resource is behind a redirect'

        problems = []
        page.on('console', lambda m: problems.append(m.text)
                if m.type == 'error' and harness_noise not in m.text else None)
        page.on('pageerror', lambda e: problems.append(str(e)))

        try:
            await page.goto(f"{prod_url}{path}", wait_until="load", timeout=45000)
            await page.wait_for_timeout(5000)
            assert problems == [], f'{path}: {problems[:3]}'
        finally:
            await page.close()

    async def test_the_globe_actually_renders_under_the_policy(
        self, browser_context, prod_url: str
    ):
        """A clean console on a page that drew nothing would pass the test
        above: that is exactly what the blocked version did."""
        page = await browser_context.new_page()
        await page.set_extra_http_headers({'X-Forwarded-Proto': 'https'})

        try:
            await page.goto(prod_url, wait_until="load", timeout=45000)
            await page.wait_for_selector('path.country', state='attached',
                                         timeout=30000)

            state = await page.evaluate("""() => ({
                d3: typeof window.d3,
                topojson: typeof window.topojson,
                countries: document.querySelectorAll('path.country').length,
            })""")

            assert state['d3'] != 'undefined'
            assert state['topojson'] != 'undefined'
            assert state['countries'] > 100
        finally:
            await page.close()


@pytest.mark.asyncio
class TestSourcesViewInteraction:
    """The Sources view's targets and timing.

    Clicking a country did nothing unless you hit a 22px beacon, the
    drawer waited out a 1.2s flight before showing anything, and the
    keyboard could only ever open the country with the most stories.
    """

    async def _sources(self, page, base_url):
        await page.goto(base_url, wait_until="networkidle")
        await page.wait_for_selector('g.marker-group', state='attached',
                                     timeout=30000)
        await page.click('#view-sources')

    @staticmethod
    def _feed_countries(base_url):
        payload = requests.get(f"{base_url}/api/globe-data", timeout=30).json()
        return {k: v for k, v in payload.items() if not k.startswith('_')}

    async def test_clicking_a_country_with_a_feed_opens_its_drawer(
        self, page: "Page", base_url: str
    ):
        """The obvious affordance. Only the beacon's 22px hit area worked."""
        countries = self._feed_countries(base_url)

        await self._sources(page, base_url)
        code = await page.evaluate('''
            () => {
                const path = document.querySelector('path.country[data-feed-country]');
                if (!path) throw new Error('no landmass carries a feed country');
                path.dispatchEvent(new MouseEvent('click', {bubbles: true}));
                return path.getAttribute('data-feed-country');
            }
        ''')

        await page.wait_for_selector('#sideDrawer.active', timeout=15000)
        assert countries[code]['name'] in await page.inner_text('#drawerTitle')

    # Written out here rather than read back off the page. An earlier
    # version of this test asked the element which country it claimed and
    # then checked the drawer matched that claim, which is circular: every
    # landmass could name the wrong country and it would still pass.
    KNOWN_LANDMASS = {
        'GB': '826',
        'US': '840',
        'CA': '124',
        'NG': '566',
        'IN': '356',
        'KE': '404',
        'AU': '036',
        'TH': '764',
        # Not 275. At this resolution Jerusalem falls inside the Palestine
        # polygon, so inferring the country from the feed's coordinates
        # handed Israel's drawer to the West Bank's shape.
        'IL': '376',
    }

    # Countries the atlas has no polygon for. Inference walked past them
    # to the next shape containing the point, which gave Singapore's
    # drawer to Malaysia.
    NO_LANDMASS = ('SG',)

    async def test_each_landmass_opens_the_country_it_actually_is(
        self, page: "Page", base_url: str
    ):
        await self._sources(page, base_url)

        mapping = await page.evaluate("""
            () => Object.fromEntries(
                [...document.querySelectorAll('path.country[data-feed-country]')]
                    .map(p => [p.getAttribute('data-feed-country'), p.__data__.id])
            )
        """)

        for code, feature_id in self.KNOWN_LANDMASS.items():
            assert mapping.get(code) == feature_id, (
                f'{code} is on feature {mapping.get(code)}, expected {feature_id}'
            )

        for code in self.NO_LANDMASS:
            assert code not in mapping, f'{code} has no polygon but claimed one'

    async def test_no_landmass_is_claimed_by_a_country_it_is_not(
        self, page: "Page", base_url: str
    ):
        """The other direction: a neighbour must not be hijacked."""
        await self._sources(page, base_url)

        claimed = await page.evaluate("""
            () => [...document.querySelectorAll('path.country[data-feed-country]')]
                .map(p => p.__data__.id)
        """)

        for hijacked in ('275', '458'):
            assert hijacked not in claimed, (
                f'feature {hijacked} was given to another country'
            )

    async def test_the_drawer_opens_without_waiting_for_the_flight(
        self, page: "Page", base_url: str
    ):
        """It used to render its stories only after a 1.2s animation, with
        nothing on screen meanwhile — the skeletons it drew were behind a
        drawer that had not opened yet."""
        await self._sources(page, base_url)
        await page.evaluate("""
            () => document.querySelector('g.marker-group .hit-area')
                .dispatchEvent(new MouseEvent('click', {bubbles: true}))
        """)

        await page.wait_for_selector('#sideDrawer.active', timeout=700)
        assert await page.locator('#drawerContent .drawer-card').count() > 0

    async def test_beacons_are_reachable_by_keyboard(
        self, page: "Page", base_url: str
    ):
        """Enter on the globe opens the highest-count country and always
        did, so most feed countries could not be reached at all."""
        countries = self._feed_countries(base_url)

        await self._sources(page, base_url)
        focusable = await page.evaluate('''
            () => [...document.querySelectorAll('g.marker-group')]
                .filter(g => g.getAttribute('tabindex') === '0').length
        ''')
        assert focusable == len(countries)

    async def test_enter_on_a_focused_beacon_opens_that_country(
        self, page: "Page", base_url: str
    ):
        countries = self._feed_countries(base_url)
        quietest = min(countries.values(), key=lambda c: c['story_count'])

        await self._sources(page, base_url)
        await page.evaluate("""
            (name) => {
                const group = [...document.querySelectorAll('g.marker-group')]
                    .find(g => g.__data__.properties.name === name);
                group.focus();
            }
        """, quietest['name'])
        await page.keyboard.press('Enter')

        await page.wait_for_selector('#sideDrawer.active', timeout=15000)
        assert quietest['name'] in await page.inner_text('#drawerTitle')


@pytest.mark.asyncio
class TestDarkCountryIndicator:
    """Silence is the signal that coverage is intact.

    Two feeds failing is a normal afternoon, so a permanent '33 of 35'
    line would become wallpaper — the same way every country being red
    made red meaningless before the beacons were rescaled. Only a country
    with no sources at all reaches this.
    """

    async def _with_dark(self, page, base_url, dark):
        async def stub(route):
            response = await route.fetch()
            payload = await response.json()
            payload['_meta']['dark_countries'] = dark
            await route.fulfill(json=payload)

        await page.route('**/api/globe-data', stub)
        await page.goto(base_url, wait_until="networkidle")
        await page.wait_for_selector('g.marker-group', state='attached',
                                     timeout=30000)
        await page.wait_for_timeout(800)

    async def test_nothing_is_shown_while_every_country_has_a_source(
        self, page: "Page", base_url: str
    ):
        await self._with_dark(page, base_url, [])

        assert await page.locator('#globe-dark-countries').count() == 0

    async def test_it_names_one_dark_country_and_links_to_sources(
        self, page: "Page", base_url: str
    ):
        await self._with_dark(
            page, base_url, [{'iso': 'PH', 'name': 'Philippines'}])

        indicator = page.locator('#globe-dark-countries')
        assert 'Philippines' in await indicator.inner_text()
        assert await indicator.locator('a').get_attribute('href') == '/sources'

    async def test_it_counts_rather_than_lists_when_many_are_dark(
        self, page: "Page", base_url: str
    ):
        """Wording that reads well at one country tends to break at
        fourteen, which is exactly when someone is looking at it."""
        many = [{'iso': f'C{i}', 'name': f'Country {i}'} for i in range(14)]
        await self._with_dark(page, base_url, many)

        text = await page.inner_text('#globe-dark-countries')

        assert '14' in text
        assert 'Country 0' not in text
        assert '1 country' not in text
