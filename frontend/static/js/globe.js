/**
 * PulsePoint Globe Visualization Module
 *
 * An interactive 3D globe visualization displaying world news by geographic location.
 * Features include:
 * - D3.js orthographic projection with country beacons
 * - Color-coded volume indicators (green/amber/red)
 * - Physics-based inertia rotation
 * - Full keyboard navigation
 * - Fly-to animations for country selection
 *
 * @module GlobeVisualization
 * @requires d3@7
 * @requires topojson@3
 *
 * @author PulsePoint Team
 * @version 1.0.0
 * @since 2026-03
 */

document.addEventListener('DOMContentLoaded', async () => {
    // Configuration
    let width = window.innerWidth;
    let height = window.innerHeight;
    const sensibility = 75;

    function calculateScale() {
        const baseScale = Math.min(width, height) / 2.5;
        if (width < 600) return baseScale * 0.9;
        if (width < 768) return baseScale * 0.95;
        return baseScale;
    }

    // Beacon encoding: two independent channels.
    //
    // Height and cap area carry volume. They are scaled against the largest
    // country in the current payload, so nothing saturates as feeds are
    // added or removed.
    //
    // Colour carries freshness — how long ago this country's newest story
    // arrived. Story count cannot drive colour: it is a function of how many
    // feeds are configured per country, so it barely moves between refreshes.
    //
    // Bands run bright-warm to dim-cool, and are the single source for the
    // beacon fill, the tooltip badge, the drawer summary and the legend.
    const ACTIVITY_BANDS = [
        { label: 'Live', maxAgeMinutes: 30, color: '#fb7185', textColor: '#0f172a', hint: '< 30m' },
        { label: 'Active', maxAgeMinutes: 180, color: '#fbbf24', textColor: '#0f172a', hint: '< 3h' },
        { label: 'Today', maxAgeMinutes: 1440, color: '#94a3b8', textColor: '#0f172a', hint: '< 24h' },
        { label: 'Quiet', maxAgeMinutes: Infinity, color: '#475569', textColor: '#f8fafc', hint: 'older' }
    ];

    /**
     * Freshness band for a country, from the age of its newest story.
     *
     * @param {Object} country - A country record from /api/globe-data.
     * @returns {{ageMinutes: number, label: string, color: string, textColor: string}}
     */
    /**
     * Display name for a country, by its ISO numeric id.
     *
     * @param {string} id - ISO 3166-1 numeric code, as the TopoJSON keys it.
     * @returns {string|undefined}
     */
    function countryName(id) {
        return countryNames[id];
    }

    /**
     * Mention record for a country, or undefined if nothing named it.
     *
     * @param {string} id - ISO 3166-1 numeric code.
     * @returns {{count: number, links: string[], atlas_name: string}|undefined}
     */
    function mentionsFor(id) {
        return mentions[id];
    }

    /**
     * Fill scale for the coverage view, rebuilt from the current payload.
     *
     * Sequential over mention count rather than banded: coverage answers
     * "how much attention", which is a volume question, where the beacons'
     * colour answers "how recently", which is not.
     *
     * @returns {function(number): string}
     */
    function coverageScale() {
        const counts = Object.values(mentions).map(m => m.count);
        return d3.scaleSequential()
            .domain([0, d3.max(counts) || 1])
            .interpolator(d3.interpolateYlOrRd);
    }

    function activityOf(country) {
        const newest = country && country.newest_published;
        const ageMinutes = newest
            ? (Date.now() - new Date(newest).getTime()) / 60000
            : Infinity;

        const band = ACTIVITY_BANDS.find(b => ageMinutes < b.maxAgeMinutes)
            || ACTIVITY_BANDS[ACTIVITY_BANDS.length - 1];

        return {
            ageMinutes,
            label: band.label,
            color: band.color,
            textColor: band.textColor
        };
    }

    /**
     * How long ago a country's newest story arrived, for display.
     *
     * @param {Object} country - A country record from /api/globe-data.
     * @returns {string}
     */
    function newestStoryText(country) {
        if (!country || !country.newest_published) return 'no dated stories';
        return window.PulsePointTime.formatRelativeTime(country.newest_published, true);
    }

    // State
    let globeData = {};
    let globeMetadata = {};

    // Display names for every country in the gazetteer, keyed by the same
    // ISO numeric id the TopoJSON uses. Served with the globe payload so
    // the client holds no country table of its own: the one it used to
    // carry disagreed with the atlas on 11 of 174 names and had 624 as
    // Timor-Leste, which is Guinea-Bissau.
    let countryNames = {};

    // Countries named in story text, keyed by the same ISO numeric id,
    // each with a mention count and the links that produced it.
    let mentions = {};

    // Atlas features by ISO numeric id. The coverage drawer flies to a
    // country's centroid, computed from the geometry already in the
    // browser rather than shipping coordinates for all 174.
    let countryFeatures = {};

    // Feed countries by atlas feature id, so clicking a landmass in the
    // Sources view opens the same drawer its beacon does.
    let feedCountryByFeature = {};

    // 'sources' draws beacons where the feeds are; 'coverage' fills the
    // countries the stories talk about. They swap rather than overlay:
    // both want the fill channel.
    const VIEW_STORAGE_KEY = 'pulsepoint-globe-view';
    const BASE_LAND_FILL = '#334155';
    let currentView = 'sources';
    let flyToTimer = null;

    // Declared here rather than beside the keyboard handler that reads it.
    // The first render happens earlier in this module body, and its
    // redraw() -> updateVisibleCountries() assigns this, which hit the
    // temporal dead zone and threw on every page load. The init block
    // swallowed the error, so the globe drew but logged a misleading
    // "Failed to load globe data" and skipped its first scheduleRedraw().
    let visibleCountries = [];

    // Respect OS-level motion preference (WCAG 2.3.3)
    const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    let isRotating = !prefersReducedMotion;
    let lastTime = 0;
    const IDLE_VELOCITY = [0.06, 0];
    let velocity = prefersReducedMotion ? [0, 0] : [...IDLE_VELOCITY];
    let dragVelocity = [0, 0];
    let skipFrame = false;
    const FRICTION = 0.98;
    const VELOCITY_THRESHOLD = 0.001;

    // Separate pause reasons
    const pauseState = {
        hover: false,
        drag: false,
        flyTo: false,
        drawer: false
    };

    function syncRotationState() {
        const shouldRotate = !(
            pauseState.hover ||
            pauseState.drag ||
            pauseState.flyTo ||
            pauseState.drawer
        );

        if (shouldRotate && !isRotating) {
            skipFrame = true;
        }

        isRotating = shouldRotate;
    }

    // Performance optimization: Throttle redraws with requestAnimationFrame
    let rafId = null;
    let needsRedraw = false;

    function scheduleRedraw() {
        if (!rafId && !needsRedraw) {
            needsRedraw = true;
            rafId = requestAnimationFrame(() => {
                if (needsRedraw) {
                    redraw();
                    needsRedraw = false;
                }
                rafId = null;
            });
        }
    }

    // Selectors
    const container = d3.select('#globe-container');
    const tooltip = d3.select('#globe-tooltip');

    // 1. Setup D3 Projection & Path
    const projection = d3.geoOrthographic()
        .scale(calculateScale())
        .center([0, 0])
        .rotate([0, -30])
        .translate([width / 2, height / 2]);

    const path = d3.geoPath().projection(projection);

    // SVG Container
    const svg = container.append('svg')
        .attr('width', width)
        .attr('height', height)
        .attr('class', 'globe-svg');

    // Groups
    const gGlobe = svg.append('g').attr('class', 'globe-group');
    const gLand = gGlobe.append('g')
        .attr('class', 'land-group')
        .attr('filter', 'url(#landTexture)');
    const gBeacons = gGlobe.append('g').attr('class', 'beacon-group');

    // Water
    gGlobe.insert('path', '.land-group')
        .datum({ type: 'Sphere' })
        .attr('class', 'water')
        .attr('d', path)
        .attr('fill', '#0f172a')
        .attr('stroke', 'rgba(59, 130, 246, 0.3)')
        .attr('stroke-width', 1);

    // Dynamic terminator group (rendered after water, before land)
    const gTerminator = gGlobe.append('g').attr('class', 'terminator-group');

    // Atmosphere ring
    const gAtmosphere = gGlobe.append('circle')
        .attr('class', 'atmosphere-ring')
        .attr('cx', width / 2)
        .attr('cy', height / 2)
        .attr('r', projection.scale())
        .attr('fill', 'url(#atmosphereGradient)')
        .attr('filter', 'url(#atmosphereBlur)')
        .style('pointer-events', 'none');

    // Light source direction in 3D (sun at 0° lon, -60° lat)
    const lightSource = [0.5, 0, -0.866];

    // Precompute static geographic coordinates of the light source
    const lightLng = Math.atan2(lightSource[1], lightSource[0]) * 180 / Math.PI;
    const lightLat = Math.asin(lightSource[2]) * 180 / Math.PI;
    const antipodeLng = lightLng + 180;
    const antipodeLat = -lightLat;

    // Pre-create the terminator generator (radius=90 gives a great circle)
    const terminatorGen = d3.geoCircle().radius(90);

    function updateTerminator() {
        const [lambda, phi] = projection.rotate();

        // Rotate antipode by current globe rotation to keep terminator fixed to light
        const rotatedAntipodeLng = antipodeLng - lambda;
        const rotatedAntipodeLat = antipodeLat - phi;

        const terminatorCircle = terminatorGen.center([rotatedAntipodeLng, rotatedAntipodeLat]);

        gTerminator.selectAll('.night-side')
            .data([terminatorCircle()])
            .join('path')
            .attr('class', 'night-side')
            .attr('d', path)
            .attr('fill', 'url(#nightGradient)')
            .style('pointer-events', 'none');
    }

    // SVG filter definitions
    const defs = svg.append('defs');

    // Atmosphere blur filter
    const atmosphereBlur = defs.append('filter')
        .attr('id', 'atmosphereBlur')
        .attr('x', '-50%')
        .attr('y', '-50%')
        .attr('width', '200%')
        .attr('height', '200%');
    atmosphereBlur.append('feGaussianBlur')
        .attr('stdDeviation', '3');

    // Land texture filter
    const landTexture = defs.append('filter')
        .attr('id', 'landTexture')
        .attr('x', '0%')
        .attr('y', '0%')
        .attr('width', '100%')
        .attr('height', '100%');
    landTexture.append('feTurbulence')
        .attr('type', 'fractalNoise')
        .attr('baseFrequency', '0.04')
        .attr('numOctaves', '3')
        .attr('result', 'noise');
    landTexture.append('feColorMatrix')
        .attr('type', 'matrix')
        .attr('values', '0 0 0 0 0   0 0 0 0 0   0 0 0 0 0   0 0 0 0.08 0')
        .attr('in', 'noise')
        .attr('result', 'coloredNoise');
    landTexture.append('feComposite')
        .attr('operator', 'in')
        .attr('in', 'coloredNoise')
        .attr('in2', 'SourceGraphic')
        .attr('result', 'texture');
    landTexture.append('feBlend')
        .attr('mode', 'multiply')
        .attr('in', 'texture')
        .attr('in2', 'SourceGraphic');

    // Night side gradient: transparent at terminator edge, dark at center
    const nightGradient = defs.append('radialGradient')
        .attr('id', 'nightGradient')
        .attr('cx', '50%')
        .attr('cy', '50%')
        .attr('r', '50%');
    nightGradient.append('stop')
        .attr('offset', '0%')
        .attr('stop-color', '#000')
        .attr('stop-opacity', '0.35');
    nightGradient.append('stop')
        .attr('offset', '85%')
        .attr('stop-color', '#000')
        .attr('stop-opacity', '0.05');
    nightGradient.append('stop')
        .attr('offset', '100%')
        .attr('stop-color', '#000')
        .attr('stop-opacity', '0');

    // Atmosphere ring gradient
    const atmosphereGradient = defs.append('radialGradient')
        .attr('id', 'atmosphereGradient')
        .attr('cx', '50%')
        .attr('cy', '50%')
        .attr('r', '50%');
    atmosphereGradient.append('stop')
        .attr('offset', '85%')
        .attr('stop-color', '#3b82f6')
        .attr('stop-opacity', '0');
    atmosphereGradient.append('stop')
        .attr('offset', '98%')
        .attr('stop-color', '#3b82f6')
        .attr('stop-opacity', '0.15');
    atmosphereGradient.append('stop')
        .attr('offset', '100%')
        .attr('stop-color', '#3b82f6')
        .attr('stop-opacity', '0');

    // Resize
    let resizeTimeout;
    window.addEventListener('resize', () => {
        clearTimeout(resizeTimeout);
        resizeTimeout = setTimeout(() => {
            width = window.innerWidth;
            height = window.innerHeight;
            const newScale = calculateScale();

            svg.attr('width', width).attr('height', height);

            projection
                .scale(newScale)
                .translate([width / 2, height / 2]);

            currentScale = newScale;
            minScale = newScale;
            maxScale = newScale * 3;

            d3.select('.atmosphere-ring')
                .attr('cx', width / 2)
                .attr('cy', height / 2)
                .attr('r', newScale);

            scheduleRedraw();
        }, 250);
    });

    // 2. Load Data
    async function loadGlobeData() {
        const loadingEl = document.getElementById('globe-loading');
        const errorEl = document.getElementById('globe-error');

        try {
            if (loadingEl) loadingEl.style.display = 'flex';
            if (errorEl) errorEl.style.display = 'none';

            const [worldData, apiResponse] = await Promise.all([
                d3.json('/static/vendor/countries-110m.json'),
                d3.json('/api/globe-data')
            ]);

            if (loadingEl) loadingEl.style.display = 'none';

            if (!apiResponse || Object.keys(apiResponse).length === 0) {
                throw new Error('No news data available');
            }

            globeMetadata = apiResponse._meta || {};
            countryNames = apiResponse._names || {};
            mentions = apiResponse._mentions || {};

            // Every underscore key is payload metadata. Filtering only
            // '_meta' by name turned each new one into a country with no
            // coordinates, drawn as a beacon at NaN.
            globeData = Object.fromEntries(
                Object.entries(apiResponse).filter(([key]) => !key.startsWith('_'))
            );

            updateTimestampDisplay();
            renderDarkCountries();
            showToast('News loaded successfully', 'success');

            return { worldData, apiResponse };
        } catch (error) {
            console.error('Failed to load globe data:', error);

            if (loadingEl) loadingEl.style.display = 'none';
            if (errorEl) errorEl.style.display = 'block';

            showToast('Failed to load news. Please try again.', 'error');
            announce('Error loading news data. Please check your connection.');

            const retryBtn = document.getElementById('retry-button');
            if (retryBtn) {
                retryBtn.onclick = async () => {
                    retryBtn.disabled = true;
                    retryBtn.textContent = 'Retrying...';
                    await loadGlobeData();
                    retryBtn.disabled = false;
                    retryBtn.textContent = 'Retry';
                };
            }

            throw error;
        }
    }

    try {
        const { worldData } = await loadGlobeData();

        const countries = topojson.feature(worldData, worldData.objects.countries);

        countries.features.forEach(feature => {
            if (feature.id) countryFeatures[feature.id] = feature;
        });

        // Which landmass belongs to which feed country, by the code the
        // payload carries. This was inferred with d3.geoContains from the
        // feed's own coordinates, on the assumption that a feed's city is
        // inside its own country. It is not always: at this resolution
        // Jerusalem falls in the Palestine polygon, and Singapore has no
        // polygon at all, so the search walked on and handed its drawer
        // to Malaysia.
        Object.values(globeData).forEach(country => {
            if (country.iso_numeric) {
                feedCountryByFeature[country.iso_numeric] = country;
            }
        });

        gLand.selectAll('path')
            .data(countries.features)
            .enter()
            .append('path')
            .attr('d', path)
            .attr('fill', '#334155')
            .attr('stroke', '#1e293b')
            .attr('stroke-width', 0.5)
            .attr('class', 'country')
            // Which feed country this landmass holds, so the Sources view
            // can open its drawer from the whole shape rather than only a
            // 22px beacon.
            .attr('data-feed-country', d => {
                const country = feedCountryByFeature[d.id];
                return country ? country.id : null;
            })
            .style('transition', 'fill 0.2s')
            .on('mouseover', function (event, d) {
                d3.select(this).attr('fill', d3.color(landFill(d)).brighter(0.4));
                showCountryLabel(event, d);
            })
            .on('mouseout', function (event, d) {
                d3.select(this).attr('fill', landFill(d));
                hideTooltip();
            })
            .on('click', function (event, d) {
                if (currentView === 'coverage') {
                    if (mentionsFor(d.id)) openCoverageDrawer(d.id);
                    return;
                }

                const country = feedCountryByFeature[d.id];
                if (country) openDrawer(country);
            })
            .on('keydown', function (event, d) {
                // Coverage only: in Sources the beacon is this country's
                // tab stop, and two stops for one country is noise.
                if (currentView !== 'coverage') return;
                if (event.key !== 'Enter' && event.key !== ' ') return;
                if (!mentionsFor(d.id)) return;

                event.preventDefault();
                event.stopPropagation();
                openCoverageDrawer(d.id);
            });

        renderBeacons();

        document.querySelectorAll('.view-button').forEach(button => {
            button.addEventListener('click', () => {
                setView(button.id === 'view-coverage' ? 'coverage' : 'sources');
            });
        });

        let storedView = null;
        try {
            storedView = localStorage.getItem(VIEW_STORAGE_KEY);
        } catch (e) {
            // Private browsing: start on the default view.
        }
        setView(storedView === 'coverage' ? 'coverage' : 'sources', false);

        scheduleRedraw();
    } catch (error) {
        console.error('Failed to load globe data:', error);
    }

    // 3. Rendering Logic
    function renderBeacons() {
        const beacons = Object.values(globeData).map(d => ({
            type: 'Feature',
            geometry: {
                type: 'Point',
                coordinates: [d.lng, d.lat]
            },
            properties: d
        }));

        // Rebuilt from the payload on every render. Height is read as a
        // length, so it scales linearly; the cap is read as an area, so its
        // radius scales by the square root.
        const maxStories = d3.max(beacons, d => d.properties.story_count) || 1;
        const stickHeight = d3.scaleLinear().domain([0, maxStories]).range([10, 72]);
        const capRadius = d3.scaleSqrt().domain([0, maxStories]).range([2.5, 11]);

        const beaconTop = d => -stickHeight(d.properties.story_count);
        const beaconColor = d => activityOf(d.properties).color;

        const markerGroups = gBeacons.selectAll('g.marker-group')
            .data(beacons)
            .enter()
            .append('g')
            .attr('class', 'marker-group')
            .on('mouseenter', (event, d) => {
                pauseState.hover = true;
                syncRotationState();
                showTooltip(event, d.properties);
                const cap = d3.select(event.currentTarget).select('.volume-cap');
                cap.attr('fill', d3.color(beaconColor(d)).brighter(0.6));
            })
            .on('mouseleave', (event, d) => {
                pauseState.hover = false;
                syncRotationState();
                hideTooltip();
                const cap = d3.select(event.currentTarget).select('.volume-cap');
                cap.attr('fill', beaconColor(d));
            })
            .on('click', (_, d) => {
                // Clicking a beacon may leave hover stuck if the drawer/backdrop takes over.
                // Clear hover explicitly, then pause through flyTo/drawer state instead.
                pauseState.hover = false;
                velocity = [0, 0];
                hideTooltip();
                syncRotationState();
                openDrawer(d.properties);
            })
            .on('keydown', (event, d) => {
                if (event.key !== 'Enter' && event.key !== ' ') return;

                event.preventDefault();
                event.stopPropagation();
                openDrawer(d.properties);
            })
            .attr('tabindex', 0)
            .attr('role', 'button')
            .attr('aria-label', d => {
                const count = d.properties.story_count;
                return `${d.properties.name}, ${count} `
                    + `${count === 1 ? 'story' : 'stories'}`;
            });

        // Invisible hit-area circle for accessible 44px minimum target size
        markerGroups.append('circle')
            .attr('class', 'hit-area')
            .attr('cy', beaconTop)
            .attr('r', 22)
            .attr('fill', 'transparent')
            .attr('cursor', 'pointer');

        markerGroups.append('circle')
            .attr('r', 4)
            .attr('fill', beaconColor)
            .attr('fill-opacity', 0.5);

        markerGroups.append('line')
            .attr('class', 'volume-stick')
            .attr('x1', 0)
            .attr('y1', 0)
            .attr('x2', 0)
            .attr('y2', beaconTop)
            .attr('stroke', beaconColor)
            .attr('stroke-width', 1)
            .attr('opacity', 0.7);

        markerGroups.append('circle')
            .attr('class', 'volume-cap')
            .attr('cy', beaconTop)
            .attr('r', d => capRadius(d.properties.story_count))
            .attr('fill', beaconColor)
            .attr('stroke', '#fff')
            .attr('stroke-width', 1)
            .attr('cursor', 'pointer');

        markerGroups.filter(d => d.properties.breaking_count > 0)
            .append('circle')
            .attr('class', 'location-pulse')
            .attr('cy', beaconTop)
            .attr('r', 15);

        renderLegend();
        redraw();
    }

    /**
     * Show one of the two globe views.
     *
     * @param {string} name - 'sources' or 'coverage'.
     * @param {boolean} [persist] - Remember the choice for next load.
     */
    function setView(name, persist = true) {
        // Coverage with nothing to draw is a blank globe and no
        // explanation. The likeliest cause is a service worker serving a
        // payload from before this view existed, so fall back rather than
        // show an empty map.
        const view = (name === 'coverage' && Object.keys(mentions).length > 0)
            ? 'coverage'
            : 'sources';

        currentView = view;

        const container = document.getElementById('globe-container');
        if (container) container.setAttribute('data-view', view);

        gBeacons.style('display', view === 'coverage' ? 'none' : null);

        if (view === 'coverage') {
            const fill = coverageScale();
            gLand.selectAll('path.country')
                .attr('fill', d => {
                    const record = mentionsFor(d.id);
                    return record ? fill(record.count) : BASE_LAND_FILL;
                });
        } else {
            gLand.selectAll('path.country').attr('fill', BASE_LAND_FILL);
        }

        gLand.selectAll('path.country').each(function (d) {
            const path = d3.select(this);
            const record = view === 'coverage' ? mentionsFor(d.id) : null;

            if (!record) {
                path.attr('tabindex', null)
                    .attr('role', null)
                    .attr('aria-label', null);
                return;
            }

            path.attr('tabindex', 0)
                .attr('role', 'button')
                .attr('aria-label',
                    `${countryName(d.id)}, ${record.count} `
                    + `${record.count === 1 ? 'mention' : 'mentions'}`);
        });

        const coverageAvailable = Object.keys(mentions).length > 0;

        document.querySelectorAll('.view-button').forEach(button => {
            const isActive = button.id === `view-${view}`;
            button.setAttribute('aria-pressed', String(isActive));
            button.classList.toggle('active', isActive);
        });

        const coverageButton = document.getElementById('view-coverage');
        if (coverageButton) {
            coverageButton.disabled = !coverageAvailable;
            coverageButton.title = coverageAvailable
                ? 'Countries the stories mention'
                : 'No countries mentioned in the current stories';
        }

        if (persist) {
            try {
                localStorage.setItem(VIEW_STORAGE_KEY, view);
            } catch (e) {
                // Private browsing: the view simply will not persist.
            }
        }

        renderLegend();
        updateTimestampDisplay();

        if (persist) {
            announce(view === 'coverage'
                ? `Coverage view. ${Object.keys(mentions).length} countries `
                  + 'mentioned in the current stories.'
                : `Sources view. ${Object.keys(globeData).length} countries with feeds.`);
        }
    }

    /**
     * Fill the legend from ACTIVITY_BANDS so it always matches the beacons.
     */
    function renderLegend() {
        const items = document.getElementById('volume-legend-items');
        if (!items) return;

        const title = document.getElementById('legend-title');
        const note = document.getElementById('legend-note');
        const caption = document.getElementById('legend-caption');

        if (currentView === 'coverage') {
            const counts = Object.values(mentions).map(m => m.count);
            const max = d3.max(counts) || 1;
            const fill = coverageScale();
            const steps = [1, Math.round(max / 2), max]
                .filter((v, i, all) => v > 0 && all.indexOf(v) === i);

            if (title) title.textContent = 'Mentions';
        const legend = document.getElementById('volume-legend');
        if (legend) legend.setAttribute('aria-label', 'Mention count key');
            items.innerHTML = steps.map(step => `
                <div class="legend-item">
                    <span class="legend-color" style="background:${fill(step)};"></span>
                    <span class="legend-label">${step}</span>
                    <span class="legend-hint">${step === 1 ? 'story' : 'stories'}</span>
                </div>
            `).join('');
            if (note) note.textContent = 'Unmentioned countries stay unfilled';
            // The anglophone feeds make this map brightest over the
            // anglophone world. Say so, rather than letting it read as a
            // claim about where news happens.
            if (caption) caption.textContent = 'Where your sources are looking';
            return;
        }

        if (title) title.textContent = 'Latest story';
        const legend = document.getElementById('volume-legend');
        if (legend) {
            legend.setAttribute('aria-label', 'Beacon colour and height key');
        }
        items.innerHTML = ACTIVITY_BANDS.map(band => `
            <div class="legend-item">
                <span class="legend-color" style="background:${band.color};"></span>
                <span class="legend-label">${band.label}</span>
                <span class="legend-hint">${band.hint}</span>
            </div>
        `).join('');
        if (note) note.textContent = 'Height & size = story count';
        if (caption) caption.textContent = '';
    }

    function redraw() {
        const center = projection.invert([width / 2, height / 2]);

        gGlobe.selectAll('path').attr('d', path);

        gBeacons.selectAll('.marker-group')
            .attr('transform', d => {
                const coords = projection(d.geometry.coordinates);
                return `translate(${coords[0]}, ${coords[1]})`;
            })
            .style('display', d => {
                const dGeo = d.geometry.coordinates;
                const distance = d3.geoDistance(dGeo, center);
                return distance > 1.57 ? 'none' : 'block';
            });

        updateTerminator();
        updateVisibleCountries();
    }

    // Rotation timer
    d3.timer((elapsed) => {
        if (!isRotating) {
            lastTime = elapsed;
            return true;
        }

        if (skipFrame) {
            lastTime = elapsed;
            skipFrame = false;
            return true;
        }

        const dt = elapsed - lastTime;
        lastTime = elapsed;

        const rotate = projection.rotate();
        projection.rotate([
            rotate[0] + velocity[0] * (dt / 16),
            rotate[1] + velocity[1] * (dt / 16)
        ]);

        // Apply friction to post-drag velocity
        const isDragging = pauseState.drag;
        if (!isDragging) {
            const hasDragMomentum = Math.abs(velocity[0] - IDLE_VELOCITY[0]) > VELOCITY_THRESHOLD
                || Math.abs(velocity[1] - IDLE_VELOCITY[1]) > VELOCITY_THRESHOLD;

            if (hasDragMomentum) {
                velocity[0] = IDLE_VELOCITY[0] + (velocity[0] - IDLE_VELOCITY[0]) * FRICTION;
                velocity[1] = IDLE_VELOCITY[1] + (velocity[1] - IDLE_VELOCITY[1]) * FRICTION;

                // Clamp to idle when below threshold
                if (Math.abs(velocity[0] - IDLE_VELOCITY[0]) < VELOCITY_THRESHOLD
                    && Math.abs(velocity[1] - IDLE_VELOCITY[1]) < VELOCITY_THRESHOLD) {
                    velocity = [...IDLE_VELOCITY];
                }
            } else {
                velocity = [...IDLE_VELOCITY];
            }
        }

        scheduleRedraw();
    });

    // Drag
    const drag = d3.drag()
        .on('start', () => {
            pauseState.drag = true;
            dragVelocity = [0, 0];
            syncRotationState();
        })
        .on('drag', (event) => {
            const k = sensibility / projection.scale();
            const rotate = projection.rotate();

            projection.rotate([
                rotate[0] + event.dx * k,
                rotate[1] - event.dy * k
            ]);

            dragVelocity = [event.dx * k, -event.dy * k];
            scheduleRedraw();
        })
        .on('end', () => {
            velocity = [dragVelocity[0] * 1.5, dragVelocity[1] * 1.5];
            pauseState.drag = false;
            syncRotationState();
        });

    container.call(drag);

    // Zoom on scroll (disabled while drawer is open)
    let currentScale = calculateScale();
    let minScale = calculateScale();
    let maxScale = calculateScale() * 3;

    container.on('wheel.zoom', (event) => {
        const drawer = document.getElementById('sideDrawer');
        if (drawer && drawer.classList.contains('active')) return;

        event.preventDefault();

        const delta = -event.deltaY;
        const zoomSensitivity = 0.05;
        currentScale = Math.max(minScale, Math.min(maxScale,
            currentScale + delta * currentScale * zoomSensitivity));

        projection.scale(currentScale);

        d3.select('.atmosphere-ring').attr('r', currentScale);

        scheduleRedraw();
    });

    // Keyboard navigation

    function announce(message) {
        const announcer = document.getElementById('globe-announcer');
        if (announcer) announcer.textContent = message;
    }

    function showToast(message, type = 'success') {
        const toast = document.getElementById('globe-toast');
        if (!toast) return;

        toast.textContent = message;
        toast.className = `globe-toast ${type} show`;

        setTimeout(() => {
            toast.classList.remove('show');
        }, 4000);
    }

    /**
     * Say when a country has lost every source, and otherwise say nothing.
     *
     * Feeds fail routinely — two of thirty-five on an ordinary afternoon —
     * so a running count would be permanently non-green and would stop
     * being read, the way every country being red made red meaningless
     * before the beacons were rescaled. Only a country with nothing left
     * reaches this, and that is rare enough to interrupt for.
     */
    function renderDarkCountries() {
        const chip = document.getElementById('globe-timestamp');
        if (!chip) return;

        const existing = document.getElementById('globe-dark-countries');
        if (existing) existing.remove();

        const dark = globeMetadata.dark_countries || [];
        if (dark.length === 0) return;

        const label = dark.length === 1
            ? `${dark[0].name} has no sources`
            : `${dark.length} countries have no sources`;

        const el = document.createElement('span');
        el.id = 'globe-dark-countries';
        el.className = 'globe-dark';
        el.innerHTML = `<a href="/sources">${escapeHtml(label)}</a>`;
        chip.appendChild(el);
    }

    function updateTimestampDisplay() {
        if (!globeMetadata.last_updated) return;

        const lastUpdated = new Date(globeMetadata.last_updated);
        const now = new Date();
        const diffMs = now - lastUpdated;
        const diffMins = Math.floor(diffMs / 60000);

        let timeText;
        if (diffMins < 1) {
            timeText = 'Just updated';
        } else if (diffMins < 60) {
            timeText = `Updated ${diffMins} minute${diffMins > 1 ? 's' : ''} ago`;
        } else {
            const diffHours = Math.floor(diffMins / 60);
            timeText = `Updated ${diffHours} hour${diffHours > 1 ? 's' : ''} ago`;
        }

        const updatedEl = document.getElementById('globe-updated');
        if (updatedEl) updatedEl.textContent = timeText;

        const statsEl = document.getElementById('globe-stats');
        if (!statsEl || globeMetadata.total_countries === undefined) return;

        if (currentView === 'coverage') {
            // Mentions, not stories: a country's number is how often it was
            // named, and more than half the stories name no country at all.
            // Showing the placed share keeps that visible.
            const placed = new Set();
            Object.values(mentions).forEach(record => {
                record.links.forEach(link => placed.add(link));
            });

            statsEl.textContent =
                `${Object.keys(mentions).length} countries mentioned • `
                + `${placed.size} of ${globeMetadata.total_stories} stories placed`;
            return;
        }

        statsEl.textContent =
            `${globeMetadata.total_countries} countries • `
            + `${globeMetadata.total_stories} stories`;
    }

    /**
     * Mentioned countries on the visible hemisphere, most mentions first.
     *
     * @returns {string[]} ISO numeric ids.
     */
    function visibleMentionedCountries() {
        const center = projection.invert([width / 2, height / 2]);

        return Object.keys(mentions)
            .filter(id => {
                const feature = countryFeatures[id];
                if (!feature) return false;
                return d3.geoDistance(d3.geoCentroid(feature), center) <= 1.57;
            })
            .sort((a, b) => mentions[b].count - mentions[a].count);
    }

    function updateVisibleCountries() {
        const center = projection.invert([width / 2, height / 2]);
        visibleCountries = Object.values(globeData)
            .filter(country => {
                const distance = d3.geoDistance([country.lng, country.lat], center);
                return distance <= 1.57;
            })
            .sort((a, b) => b.story_count - a.story_count);
    }

    container.on('keydown', (event) => {
        const rotateSpeed = 2;
        const drawer = document.getElementById('sideDrawer');
        const isDrawerOpen = drawer && drawer.classList.contains('active');

        switch (event.key) {
            case 'ArrowLeft': {
                event.preventDefault();
                const rotateLeft = projection.rotate();
                projection.rotate([rotateLeft[0] - rotateSpeed, rotateLeft[1]]);
                scheduleRedraw();
                break;
            }

            case 'ArrowRight': {
                event.preventDefault();
                const rotateRight = projection.rotate();
                projection.rotate([rotateRight[0] + rotateSpeed, rotateRight[1]]);
                scheduleRedraw();
                break;
            }

            case 'ArrowUp': {
                event.preventDefault();
                const rotateUp = projection.rotate();
                projection.rotate([rotateUp[0], Math.max(rotateUp[1] - rotateSpeed, -90)]);
                scheduleRedraw();
                break;
            }

            case 'ArrowDown': {
                event.preventDefault();
                const rotateDown = projection.rotate();
                projection.rotate([rotateDown[0], Math.min(rotateDown[1] + rotateSpeed, 90)]);
                scheduleRedraw();
                break;
            }

            case 'Enter':
            case ' ': {
                event.preventDefault();
                if (isDrawerOpen) {
                    const firstLink = drawer.querySelector('.card-title a');
                    if (firstLink) {
                        announce('Opening article in new tab');
                        firstLink.click();
                    }
                } else if (currentView === 'coverage') {
                    // updateVisibleCountries() only knows feed countries, so
                    // in this view it would open one that is not on screen.
                    const mentioned = visibleMentionedCountries();
                    if (mentioned.length > 0) {
                        openCoverageDrawer(mentioned[0]);
                    } else {
                        announce('No mentioned countries visible. Use arrow keys to rotate the globe.');
                    }
                } else {
                    updateVisibleCountries();
                    if (visibleCountries.length > 0) {
                        const country = visibleCountries[0];
                        announce(`Opening ${country.name} news with ${country.story_count} stories`);
                        openDrawer(country);
                    } else {
                        announce('No countries visible. Use arrow keys to rotate the globe.');
                    }
                }
                break;
            }

            case 'Escape': {
                event.preventDefault();
                if (isDrawerOpen) {
                    closeDrawer();
                    announce('News drawer closed');
                    container.focus();
                } else {
                    const helpOverlay = document.getElementById('keyboard-help');
                    if (helpOverlay && helpOverlay.classList.contains('active')) {
                        closeKeyboardHelp();
                    }
                }
                break;
            }

            case 'j':
            case 'J':
                event.preventDefault();
                if (isDrawerOpen) {
                    navigateStories('next');
                } else {
                    announce('Open a country drawer first to navigate stories');
                }
                break;

            case 'k':
            case 'K':
                event.preventDefault();
                if (isDrawerOpen) {
                    navigateStories('prev');
                } else {
                    announce('Open a country drawer first to navigate stories');
                }
                break;

            case '?':
                event.preventDefault();
                toggleKeyboardHelp();
                break;

            case 'Tab':
            case 'Shift+Tab':
                return;

            default:
                return;
        }
    });

    function navigateStories(direction) {
        const drawer = document.getElementById('sideDrawer');
        if (!drawer || !drawer.classList.contains('active')) return;

        const cards = Array.from(drawer.querySelectorAll('.drawer-card'));
        if (cards.length === 0) return;

        const currentFocus = document.activeElement;
        let currentIndex = cards.findIndex(card => card.contains(currentFocus) || card === currentFocus);

        let newIndex;
        if (currentIndex === -1) {
            newIndex = direction === 'next' ? 0 : cards.length - 1;
        } else {
            newIndex = direction === 'next'
                ? (currentIndex + 1) % cards.length
                : (currentIndex - 1 + cards.length) % cards.length;
        }

        const titleLink = cards[newIndex].querySelector('.card-title a');
        if (titleLink) {
            titleLink.focus();

            const storyTitle = titleLink.textContent.trim();
            const position = newIndex + 1;
            const total = cards.length;
            announce(`Story ${position} of ${total}: ${storyTitle}`);
        }
    }

    function toggleKeyboardHelp() {
        const helpOverlay = document.getElementById('keyboard-help');

        if (!helpOverlay) {
            createKeyboardHelpOverlay();
            return;
        }

        if (helpOverlay.classList.contains('active')) {
            closeKeyboardHelp();
        } else {
            helpOverlay.classList.add('active');
            helpOverlay.setAttribute('aria-hidden', 'false');
            announce('Keyboard shortcuts help opened');
        }
    }

    function closeKeyboardHelp() {
        const helpOverlay = document.getElementById('keyboard-help');
        if (helpOverlay) {
            helpOverlay.classList.remove('active');
            helpOverlay.setAttribute('aria-hidden', 'true');
            announce('Keyboard shortcuts help closed');
            container.focus();
        }
    }

    function createKeyboardHelpOverlay() {
        const helpHTML = `
            <div id="keyboard-help" class="keyboard-help-overlay active" aria-hidden="false" role="dialog" aria-labelledby="keyboard-help-title">
                <div class="keyboard-help-content">
                <div class="keyboard-help-header">
                    <h2 id="keyboard-help-title">⌨️ Keyboard Shortcuts</h2>
                    <button class="keyboard-help-close" aria-label="Close keyboard shortcuts help">×</button>
                </div>
                <div class="keyboard-help-body">
                    <div class="shortcut-section">
                        <h3>Globe Navigation</h3>
                        <div class="shortcut-list">
                            <div class="shortcut-item">
                                <kbd>←</kbd> <kbd>→</kbd> <kbd>↑</kbd> <kbd>↓</kbd>
                                <span>Rotate the globe</span>
                            </div>
                            <div class="shortcut-item">
                                <kbd>Enter</kbd> / <kbd>Space</kbd>
                                <span>Select country & open news</span>
                            </div>
                        </div>
                    </div>
                    <div class="shortcut-section">
                        <h3>Views</h3>
                        <div class="shortcut-list">
                            <div class="shortcut-item">
                                <kbd>Tab</kbd>
                                <span>Reach the Sources / Coverage toggle</span>
                            </div>
                            <div class="shortcut-item">
                                <kbd>Enter</kbd>
                                <span>In Coverage, open the most-mentioned country in view</span>
                            </div>
                            <div class="shortcut-item">
                                <kbd>Tab</kbd>
                                <span>In Coverage, step through the countries that were mentioned</span>
                            </div>
                        </div>
                    </div>
                    <div class="shortcut-section">
                        <h3>News Drawer</h3>
                        <div class="shortcut-list">
                            <div class="shortcut-item">
                                <kbd>Tab</kbd>
                                <span>Navigate between stories</span>
                            </div>
                            <div class="shortcut-item">
                                <kbd>J</kbd>
                                <span>Next story (Vim-style)</span>
                            </div>
                            <div class="shortcut-item">
                                <kbd>K</kbd>
                                <span>Previous story (Vim-style)</span>
                            </div>
                            <div class="shortcut-item">
                                <kbd>Enter</kbd>
                                <span>Open article in new tab</span>
                            </div>
                            <div class="shortcut-item">
                                <kbd>Escape</kbd>
                                <span>Close drawer</span>
                            </div>
                        </div>
                    </div>
                    <div class="shortcut-section">
                        <h3>General</h3>
                        <div class="shortcut-list">
                            <div class="shortcut-item">
                                <kbd>?</kbd>
                                <span>Show this help</span>
                            </div>
                            <div class="shortcut-item">
                                <kbd>Escape</kbd>
                                <span>Close overlays</span>
                            </div>
                        </div>
                    </div>
                </div>
                </div>
            </div>
            <div class="keyboard-help-backdrop"></div>
        `;

        document.body.insertAdjacentHTML('beforeend', helpHTML);

        document.querySelectorAll('.keyboard-help-close, .keyboard-help-backdrop')
            .forEach(el => el.addEventListener('click', closeKeyboardHelp));

        const helpOverlay = document.getElementById('keyboard-help');
        helpOverlay.classList.add('active');
        helpOverlay.setAttribute('aria-hidden', 'false');
        announce('Keyboard shortcuts help opened');
    }

    /**
     * Make every bookmark button in a drawer save and unsave.
     *
     * @param {HTMLElement} container - The drawer's content element.
     */
    function wireDrawerBookmarks(container) {
        container.querySelectorAll('.drawer-bookmark').forEach(function (btn) {
            btn.addEventListener('click', function (e) {
                e.stopPropagation();
                e.preventDefault();
                var article = {
                    title: btn.getAttribute('data-title'),
                    link: btn.getAttribute('data-link'),
                    source: btn.getAttribute('data-source'),
                    summary: btn.getAttribute('data-summary')
                };
                var saved = window.PulsePointBookmarks.toggle(article);
                if (saved) {
                    btn.classList.add('saved');
                    btn.setAttribute('aria-label', 'Remove from saved');
                    btn.querySelector('svg').setAttribute('fill', 'currentColor');
                } else {
                    btn.classList.remove('saved');
                    btn.setAttribute('aria-label', 'Save article');
                    btn.querySelector('svg').setAttribute('fill', 'none');
                }
            });
        });
    }

    function buildBookmarkButton(story) {
        var isBookmarked = window.PulsePointBookmarks && window.PulsePointBookmarks.isSaved(story.link);
        return '<button class="bookmark-btn drawer-bookmark' + (isBookmarked ? ' saved' : '') + '" data-link="' + escapeHtml(story.link) + '" data-title="' + escapeHtml(story.title) + '" data-source="' + escapeHtml(story.source) + '" data-summary="' + escapeHtml(story.summary || '') + '" aria-label="' + (isBookmarked ? 'Remove from saved' : 'Save article') + '" title="Save for later"><svg xmlns="http://www.w3.org/2000/svg" fill="' + (isBookmarked ? 'currentColor' : 'none') + '" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true" width="16" height="16"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 5a2 2 0 012-2h10a2 2 0 012 2v16l-7-3.5L5 21V5z"/></svg></button>';
    }

    /**
     * One story card. Shared by both drawers so they cannot drift apart.
     *
     * @param {Object} story - Story record from the payload.
     * @param {number} index - Position, used only to stagger the entrance.
     * @returns {string}
     */
    function storyCardHTML(story, index) {
        const recency = story.recency || 'old';
        const recencyBadge = getRecencyBadge(recency);
        // Capped: a country with 60 stories would otherwise leave the last
        // card arriving nearly five seconds after the drawer opened.
        const animationDelay = Math.min(index, 12) * 0.08;
        const domain = escapeHtml(extractDomain(story.link));
        const readingTime = calculateReadingTime(story.summary);
        const absoluteDate = escapeHtml(formatAbsoluteDate(story.published));
        const cleanSummary = escapeHtml((story.summary || '').replace(/<[^>]*>?/gm, '').trim());

        return `
            <article class="drawer-card" data-recency="${recency}" style="animation-delay: ${animationDelay}s">
                <div class="card-header">
                    <h3 class="card-title">
                        <a href="${escapeHtml(story.link)}"
                           target="_blank"
                           rel="noopener noreferrer"
                           aria-label="Read full article on ${escapeHtml(story.source)} (opens in new tab)">
                            ${escapeHtml(story.title)}
                            <span class="external-icon" aria-hidden="true">↗</span>
                        </a>
                    </h3>
                    ${buildBookmarkButton(story)}
                    ${recencyBadge}
                </div>
                <div class="meta">
                    <span class="meta-source" title="Source: ${domain}">
                        <span class="source-icon" aria-hidden="true">📰</span>
                        ${escapeHtml(story.source)}
                    </span>
                    <span class="meta-domain">${domain}</span>
                    <span class="meta-time" title="${absoluteDate}">
                        <time datetime="${escapeHtml(story.published)}">${window.PulsePointTime.formatRelativeTime(story.published, true)}</time>
                    </span>
                    <span class="meta-read-time" title="Estimated reading time">
                        <span aria-hidden="true">📖</span>
                        ${readingTime}
                    </span>
                </div>
                <div class="card-summary">
                    <p class="summary-text">${cleanSummary.substring(0, 180)}...</p>
                </div>
            </article>
        `;
    }

    function getRecencyBadge(recency) {
        const badges = {
            breaking: '<span class="recency-badge breaking">BREAKING</span>',
            recent: '<span class="recency-badge recent">NEW</span>',
            old: ''
        };
        return badges[recency] || '';
    }

    function calculateReadingTime(summary) {
        if (!summary) return '< 1 min read';

        const wordsPerMinute = 200;
        const text = summary.replace(/<[^>]*>?/gm, '');
        const words = text.split(/\s+/).filter(w => w.length > 0).length;
        const minutes = Math.ceil(words / wordsPerMinute);

        return minutes < 1 ? '< 1 min read' : `${minutes} min read`;
    }

    function escapeHtml(str) {
        if (!str) return '';
        const div = document.createElement('div');
        div.appendChild(document.createTextNode(str));

        // A text node's innerHTML escapes & < > but leaves quotes alone,
        // and every caller here drops the result inside an HTML attribute
        // — data-title, href, aria-label. Story text is whatever the feeds
        // serve, and bleach.clean(tags=[]) leaves a double quote intact
        // server-side, so without this a title can close the attribute and
        // add its own.
        return div.innerHTML.replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function extractDomain(url) {
        if (!url) return 'unknown';

        try {
            const hostname = new URL(url).hostname;
            return hostname.replace('www.', '');
        } catch {
            return 'unknown';
        }
    }

    function formatAbsoluteDate(dateString) {
        if (!dateString) return '';

        try {
            const date = new Date(dateString);
            return date.toLocaleString('en-US', {
                year: 'numeric',
                month: 'short',
                day: 'numeric',
                hour: '2-digit',
                minute: '2-digit'
            });
        } catch {
            return dateString;
        }
    }

    // 4. UI Interactions
    function showTooltip(event, data) {
        const pop = data.population ? data.population.toLocaleString() : 'N/A';
        const area = data.area_sq_km ? `${data.area_sq_km.toLocaleString()} km²` : 'N/A';
        const langs = data.languages && data.languages.length ? data.languages.join(', ') : 'N/A';

        const activity = activityOf(data);

        tooltip
            .style('opacity', 0)
            .html(`
                <strong>${data.name}</strong><br/>
                <div style="margin-top:4px; font-size:0.8em; line-height:1.4; color:#ccc;">
                    Population: ${pop}<br/>
                    Area: ${area}<br/>
                    Languages: ${langs}
                </div>
                <div style="margin-top:4px; border-top:1px solid #444; padding-top:4px; display:flex; justify-content:space-between; align-items:center; gap:8px;">
                    <span>${data.story_count} stories &middot; newest ${newestStoryText(data)}</span>
                    <span style="background:${activity.color}; color:${activity.textColor}; padding:2px 8px; border-radius:4px; font-size:0.7em; font-weight:bold;">
                        ${activity.label}
                    </span>
                </div>
            `);

        positionTooltip(event);
    }

    /**
     * Place the tooltip near the cursor, clamped to stay fully on screen.
     * Flips below the cursor when it would overflow the top edge.
     */
    function positionTooltip(event) {
        const rect = tooltip.node().getBoundingClientRect();
        const margin = 8;
        let left = event.pageX;
        let top = event.pageY - 10;

        if (left + rect.width / 2 > window.innerWidth - margin) {
            left = window.innerWidth - rect.width / 2 - margin;
        }
        if (left - rect.width / 2 < margin) {
            left = rect.width / 2 + margin;
        }

        if (top - rect.height < margin) {
            top = event.pageY + rect.height + 10;
        }

        tooltip
            .style('left', `${left}px`)
            .style('top', `${top}px`)
            .style('opacity', 1);
    }

    function hideTooltip() {
        tooltip.style('opacity', 0);
    }

    /**
     * The resting fill for a country path in the current view.
     *
     * @param {Object} d - TopoJSON feature.
     * @returns {string}
     */
    function landFill(d) {
        if (currentView !== 'coverage') return BASE_LAND_FILL;

        const record = mentionsFor(d.id);
        return record ? coverageScale()(record.count) : BASE_LAND_FILL;
    }

    function showCountryLabel(event, d) {
        const name = countryName(d.id);
        if (!name) return;

        const record = currentView === 'coverage' ? mentionsFor(d.id) : null;
        const detail = record
            ? `<br/><span style="font-size:0.8em; color:#ccc;">${record.count} `
              + `${record.count === 1 ? 'mention' : 'mentions'}</span>`
            : '';

        tooltip
            .style('opacity', 0)
            .html(`<strong>${name}</strong>${detail}`);

        positionTooltip(event);
    }

    function flyToCountry(countryData, duration = 1500) {
        const targetLng = countryData.lng;
        const targetLat = countryData.lat;
        const targetRotate = [-targetLng, -targetLat];
        const startRotate = projection.rotate();

        pauseState.flyTo = true;
        velocity = [0, 0];
        syncRotationState();

        if (flyToTimer) {
            flyToTimer.stop();
            flyToTimer = null;
        }

        return new Promise((resolve) => {
            flyToTimer = d3.timer((elapsed) => {
                const t = elapsed / duration;

                if (t >= 1) {
                    projection.rotate(targetRotate);
                    scheduleRedraw();

                    pauseState.flyTo = false;
                    syncRotationState();

                    flyToTimer.stop();
                    flyToTimer = null;
                    resolve();
                    return true;
                }

                const ease = t < 0.5
                    ? 4 * t * t * t
                    : 1 - Math.pow(-2 * t + 2, 3) / 2;

                const currentRotate = [
                    startRotate[0] + (targetRotate[0] - startRotate[0]) * ease,
                    startRotate[1] + (targetRotate[1] - startRotate[1]) * ease
                ];

                projection.rotate(currentRotate);
                scheduleRedraw();
            });
        });
    }

    // Focus trap for modal drawer (ARIA Authoring Practices: Dialog Modal)
    let focusTrapCleanup = null;

    function activateFocusTrap(drawerEl) {
        function handleKeydown(e) {
            if (e.key !== 'Tab') return;

            const focusable = drawerEl.querySelectorAll(
                'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])'
            );
            if (focusable.length === 0) return;

            const first = focusable[0];
            const last = focusable[focusable.length - 1];

            if (e.shiftKey && document.activeElement === first) {
                e.preventDefault();
                last.focus();
            } else if (!e.shiftKey && document.activeElement === last) {
                e.preventDefault();
                first.focus();
            }
        }

        drawerEl.addEventListener('keydown', handleKeydown);

        // Return cleanup function
        return () => drawerEl.removeEventListener('keydown', handleKeydown);
    }

    function openDrawer(data) {
        const drawer = document.getElementById('sideDrawer');
        const backdrop = document.getElementById('drawerBackdrop');
        const title = document.getElementById('drawerTitle');
        const content = document.getElementById('drawerContent');
        const closeBtn = drawer.querySelector('.drawer-close');

        title.textContent = `${data.name} News`;

        if (!data || !data.stories || !Array.isArray(data.stories) || data.stories.length === 0) {
            console.error('Invalid or missing stories data:', data);
            showToast('No stories available for this country', 'error');
            return;
        }

        // Open first, fly second. This used to wait out a 1.2s flight
        // before showing anything — and the skeleton cards it rendered to
        // cover that wait were inside a drawer that had not opened yet, so
        // the reader watched an unchanged globe and then a finished list.
        drawer.classList.add('active');
        backdrop.classList.add('active');
        drawer.setAttribute('aria-hidden', 'false');

        if (focusTrapCleanup) focusTrapCleanup();
        focusTrapCleanup = activateFocusTrap(drawer);

        if (prefersReducedMotion) {
            projection.rotate([-data.lng, -data.lat]);
            scheduleRedraw();
        } else {
            flyToCountry(data, 900);
        }

        const recencyPriority = { breaking: 0, recent: 1, old: 2 };
        const sortedStories = [...data.stories].sort((a, b) => {
            const priorityA = recencyPriority[a.recency || 'old'];
            const priorityB = recencyPriority[b.recency || 'old'];

            if (priorityA !== priorityB) {
                return priorityA - priorityB;
            }

            return new Date(b.published) - new Date(a.published);
        });

        // Country metadata summary — provides keyboard users with
        // the same demographic context that mouse users see in the tooltip
        const pop = data.population ? data.population.toLocaleString() : null;
        const area = data.area_sq_km ? `${data.area_sq_km.toLocaleString()} km²` : null;
        const langs = data.languages && data.languages.length ? data.languages.join(', ') : null;
        const activity = activityOf(data);

        const metaItems = [
            pop ? `<span>Pop: ${pop}</span>` : '',
            area ? `<span>Area: ${area}</span>` : '',
            langs ? `<span>Languages: ${langs}</span>` : ''
        ].filter(Boolean).join('<span class="country-meta-sep" aria-hidden="true"> · </span>');

        const countrySummaryHTML = `
            <div class="drawer-country-summary" role="region" aria-label="Country information">
                <div class="country-meta-row">${metaItems}</div>
                <div class="country-volume-row">
                    <span>${data.story_count} stories &middot; newest ${newestStoryText(data)}</span>
                    <span class="volume-badge" style="background:${activity.color}; color:${activity.textColor};">${activity.label}</span>
                </div>
            </div>
        `;

        content.innerHTML = countrySummaryHTML
            + sortedStories.map(storyCardHTML).join('');

        content.querySelectorAll('.drawer-card').forEach(card => {
            card.classList.add('card-entrance');
        });

        wireDrawerBookmarks(content);

        announce(
            `Showing ${data.story_count} news stories from ${data.name}. `
            + `Newest ${newestStoryText(data)}. Activity: ${activity.label}.`
        );

        setTimeout(() => {
        closeBtn.focus();
        }, 100);
    }

    /**
     * Stories mentioning a country, grouped by the sources that ran them.
     *
     * Deliberately not openDrawer(): that one assumes a feed country. It
     * returns early without data.stories, flies to data.lng/data.lat —
     * undefined here, which rotates the projection to NaN and blanks the
     * globe — and renders demographics known for only the 18 countries
     * with a feed.
     *
     * @param {string} id - ISO 3166-1 numeric code of a mentioned country.
     */
    function openCoverageDrawer(id) {
        const record = mentionsFor(id);
        if (!record) return;

        const byLink = {};
        Object.values(globeData).forEach(country => {
            (country.stories || []).forEach(story => {
                if (!byLink[story.link]) byLink[story.link] = story;
            });
        });

        const stories = record.links.map(link => byLink[link]).filter(Boolean);
        if (stories.length === 0) return;

        const name = countryName(id) || record.atlas_name;
        const drawer = document.getElementById('sideDrawer');
        const backdrop = document.getElementById('drawerBackdrop');
        const content = document.getElementById('drawerContent');
        const closeBtn = drawer.querySelector('.drawer-close');

        document.getElementById('drawerTitle').textContent = `${name} in the news`;

        const groups = {};
        stories.forEach(story => {
            (groups[story.source] = groups[story.source] || []).push(story);
        });

        const ordered = Object.entries(groups).sort(
            (a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0])
        );

        let index = 0;
        content.innerHTML = `
            <div class="drawer-country-summary" role="region" aria-label="Coverage summary">
                <div class="country-volume-row">
                    <span>${stories.length} ${stories.length === 1 ? 'story' : 'stories'} mentioning ${escapeHtml(name)}</span>
                    <span class="volume-badge" style="background:#475569; color:#f8fafc;">${ordered.length} ${ordered.length === 1 ? 'source' : 'sources'}</span>
                </div>
            </div>
        ` + ordered.map(([source, items]) => `
            <section class="drawer-source-group">
                <h4 class="drawer-source-name">
                    ${escapeHtml(source)}
                    <span class="drawer-source-count">${items.length}</span>
                </h4>
                ${items.map(story => storyCardHTML(story, index++)).join('')}
            </section>
        `).join('');

        content.querySelectorAll('.drawer-card').forEach(card => {
            card.classList.add('card-entrance');
        });
        wireDrawerBookmarks(content);

        // The payload has no coordinates for a mentioned country, and an
        // atlas without this id — microstates have no polygon at 110m —
        // must not reach d3.geoCentroid(undefined).
        const feature = countryFeatures[id];
        if (feature) {
            const [lng, lat] = d3.geoCentroid(feature);

            if (prefersReducedMotion) {
                projection.rotate([-lng, -lat]);
                scheduleRedraw();
            } else {
                flyToCountry({ lng, lat }, 900);
            }
        }

        drawer.classList.add('active');
        backdrop.classList.add('active');
        drawer.setAttribute('aria-hidden', 'false');

        if (focusTrapCleanup) focusTrapCleanup();
        focusTrapCleanup = activateFocusTrap(drawer);

        announce(
            `${stories.length} stories mentioning ${name}, `
            + `from ${ordered.length} ${ordered.length === 1 ? 'source' : 'sources'}.`
        );

        setTimeout(() => closeBtn.focus(), 100);
    }

    window.closeDrawer = function () {
        const drawer = document.getElementById('sideDrawer');
        const backdrop = document.getElementById('drawerBackdrop');

        drawer.classList.remove('active');
        backdrop.classList.remove('active');
        drawer.setAttribute('aria-hidden', 'true');

        // Release focus trap
        if (focusTrapCleanup) {
            focusTrapCleanup();
            focusTrapCleanup = null;
        }

        if (flyToTimer) {
            flyToTimer.stop();
            flyToTimer = null;
            pauseState.flyTo = false;
        }

        const globeContainer = document.getElementById('globe-container');
        if (globeContainer) {
            globeContainer.focus();
        }

        syncRotationState();
    };

    document.querySelectorAll('#drawerBackdrop, .drawer-close')
        .forEach(el => el.addEventListener('click', () => closeDrawer()));

    const drawerElement = document.getElementById('sideDrawer');
    if (drawerElement) {
        const drawerObserver = new MutationObserver(() => {
            pauseState.drawer = drawerElement.classList.contains('active');
            syncRotationState();
        });

        drawerObserver.observe(drawerElement, {
            attributes: true,
            attributeFilter: ['class']
        });

        pauseState.drawer = drawerElement.classList.contains('active');
        syncRotationState();
    }

    window.closeKeyboardHelp = closeKeyboardHelp;

    const themeToggle = document.getElementById('globe-theme-toggle');
    if (themeToggle) {
        themeToggle.addEventListener('click', window.PulsePointTheme.cycle);
    }

    const keyboardHelpButton = document.getElementById('keyboard-help-button');
    if (keyboardHelpButton) {
        keyboardHelpButton.addEventListener('click', (e) => {
            e.preventDefault();
            toggleKeyboardHelp();
        });
    }
});