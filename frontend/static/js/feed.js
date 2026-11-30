/** Feed page: search, source chips, briefing, bookmarks, pull-to-refresh. */
var articleItems, articleCount, noResults, articlesGrid, totalArticles;
// Links of the topic cluster currently pinned, or null for all articles.
var clusterLinks = null;

// Search/Filter functionality
function initializeSearch() {
    const searchInput = document.getElementById('searchInput');
    const clearButton = document.getElementById('clearSearch');
    const clearSearchBtn = document.getElementById('clearSearchBtn');
    articleCount = document.getElementById('articleCount');
    noResults = document.getElementById('noResults');
    articlesGrid = document.getElementById('articlesGrid');
    articleItems = document.querySelectorAll('.article-item');
    totalArticles = articleItems.length;

    // Debounce function to limit search execution frequency
    function debounce(func, wait) {
        let timeout;
        return function executedFunction(...args) {
            const later = () => {
                clearTimeout(timeout);
                func(...args);
            };
            clearTimeout(timeout);
            timeout = setTimeout(later, wait);
        };
    }

    var sourceChipsEl = document.getElementById('sourceChips');
    var allSources = [];
    var sourceState = {};

    articleItems.forEach(function (item) {
        var s = item.getAttribute('data-source');
        if (s && allSources.indexOf(s) === -1) {
            allSources.push(s);
        }
    });
    allSources.sort();

    var storedSources = localStorage.getItem('pulsepoint-sources');
    if (storedSources) {
        try {
            sourceState = JSON.parse(storedSources);
        } catch (e) {
            sourceState = {};
        }
    }

    function renderChips() {
        var chipsHTML = '<span style="font-size:0.75rem; color:var(--color-text-muted); font-weight:500; margin-right:0.25rem;">Sources:</span>';
        allSources.forEach(function (src) {
            var enabled = sourceState[src] !== false;
            chipsHTML += '<span class="source-chip ' + (enabled ? 'active' : 'inactive') + '" data-source="' + src + '">' + src + '</span>';
        });
        chipsHTML += '<span class="chip-actions"><button class="chip-action" id="selectAllSources">All</button><button class="chip-action" id="clearAllSources">None</button></span>';
        sourceChipsEl.innerHTML = chipsHTML;

        document.querySelectorAll('.source-chip').forEach(function (chip) {
            chip.addEventListener('click', function () {
                var src = this.getAttribute('data-source');
                sourceState[src] = sourceState[src] === false;
                localStorage.setItem('pulsepoint-sources', JSON.stringify(sourceState));
                renderChips();
                applyAllFilters(searchInput.value);
            });
        });

        document.getElementById('selectAllSources').addEventListener('click', function () {
            allSources.forEach(function (s) { sourceState[s] = true; });
            localStorage.setItem('pulsepoint-sources', JSON.stringify(sourceState));
            renderChips();
            applyAllFilters(searchInput.value);
        });

        document.getElementById('clearAllSources').addEventListener('click', function () {
            allSources.forEach(function (s) { sourceState[s] = false; });
            localStorage.setItem('pulsepoint-sources', JSON.stringify(sourceState));
            renderChips();
            applyAllFilters(searchInput.value);
        });
    }

    function applySourceFilter(item) {
        var src = item.getAttribute('data-source');
        if (!src) return true;
        if (Object.keys(sourceState).length === 0) return true;
        return sourceState[src] !== false;
    }

    renderChips();

    // Filter articles based on search query and source state
    function applyAllFilters(query) {
        var searchTerm = query.toLowerCase().trim();
        var visibleCount = 0;

        articleItems.forEach(function (item) {
            var title = item.getAttribute('data-title') || '';
            var summary = item.getAttribute('data-summary') || '';
            var matches = title.includes(searchTerm) || summary.includes(searchTerm);
            var sourceOk = applySourceFilter(item);
            var clusterOk = clusterLinks === null ||
                clusterLinks.indexOf(item.getAttribute('data-link')) !== -1;

            if (matches && sourceOk && clusterOk) {
                item.style.display = '';
                visibleCount++;
            } else {
                item.style.display = 'none';
            }
        });

        var filtering = searchTerm || clusterLinks !== null ||
            Object.values(sourceState).some(function (v) { return v === false; });

        if (filtering) {
            articleCount.textContent = 'Showing ' + visibleCount + ' of ' + totalArticles + ' articles';
        } else {
            articleCount.textContent = 'Showing ' + totalArticles + ' articles';
        }

        if (visibleCount === 0 && filtering) {
            noResults.style.display = 'flex';
            articlesGrid.style.display = 'none';
        } else {
            noResults.style.display = 'none';
            articlesGrid.style.display = '';
        }

        if (searchTerm) {
            clearButton.style.display = 'flex';
        } else {
            clearButton.style.display = 'none';
        }
    }

    // Clear search
    function clearSearch() {
        searchInput.value = '';
        setClusterFilter(null);
        searchInput.focus();
    }

    // Pin the feed to one topic cluster, or pass null to release it.
    function setClusterFilter(links) {
        clusterLinks = links;
        document.querySelectorAll('.briefing-topic-chip').forEach(function (el) {
            el.classList.toggle('active', el.dataset.pinned === 'true');
        });
        applyAllFilters(searchInput.value);
    }

    // Event listeners
    searchInput.addEventListener('input', debounce(function (e) {
        applyAllFilters(e.target.value);
    }, 300));

    clearButton.addEventListener('click', clearSearch);
    clearSearchBtn.addEventListener('click', clearSearch);

    // Allow Enter key to trigger search immediately (bypass debounce)
    searchInput.addEventListener('keypress', function (e) {
        if (e.key === 'Enter') {
            applyAllFilters(e.target.value);
        }
    });
}

// Update all timestamps on page load
document.addEventListener('DOMContentLoaded', function () {
    // Format timestamps
    const timeElements = document.querySelectorAll('.news-date[data-timestamp]');
    timeElements.forEach(function (elem) {
        const timestamp = elem.getAttribute('data-timestamp');
        elem.textContent = window.PulsePointTime.formatRelativeTime(timestamp);
    });

    document.querySelectorAll('.read-time').forEach(function (el) {
        var summary = el.getAttribute('data-summary') || '';
        var words = summary.split(/\s+/).filter(function (w) { return w.length > 0; }).length;
        var minutes = Math.ceil(words / 200);
        el.textContent = minutes < 1 ? '~<1 min read' : '~' + minutes + ' min read';
    });

    // Initialize search functionality
    initializeSearch();

    fetch('/api/briefing')
        .then(function (r) { return r.json(); })
        .then(function (data) {
            var container = document.getElementById('briefingContainer');
            if (!data.available) {
                container.style.display = 'block';
                document.getElementById('briefingSummary').textContent = 'Briefing unavailable. Start Ollama locally and refresh to enable AI-powered summaries.';
                document.getElementById('briefingTopics').style.display = 'none';
                return;
            }
            container.style.display = 'block';
            document.getElementById('briefingSummary').textContent = data.summary;

            var topicsEl = document.getElementById('briefingTopics');
            (data.topics || []).forEach(function (t) {
                var chip = document.createElement('span');
                chip.className = 'briefing-topic-chip';
                chip.innerHTML = t.label + ' <span class="briefing-topic-count">' + t.article_count + '</span>';
                chip.title = 'Sources: ' + (t.sources || []).join(', ');
                chip.addEventListener('click', function () {
                    var pinning = chip.dataset.pinned !== 'true';
                    document.querySelectorAll('.briefing-topic-chip').forEach(function (el) {
                        el.dataset.pinned = 'false';
                    });
                    chip.dataset.pinned = pinning ? 'true' : 'false';
                    setClusterFilter(pinning ? (t.links || []) : null);
                });
                topicsEl.appendChild(chip);
            });
        })
        .catch(function () {
            document.getElementById('briefingContainer').style.display = 'none';
        });

    var briefingToggle = document.getElementById('briefingToggle');
    var briefingContent = document.getElementById('briefingContent');
    briefingToggle.addEventListener('click', function () {
        if (briefingContent.style.display === 'none') {
            briefingContent.style.display = '';
            briefingToggle.textContent = '\u2212';
        } else {
            briefingContent.style.display = 'none';
            briefingToggle.textContent = '+';
        }
    });

    // Initialize bookmark buttons
    document.querySelectorAll('.bookmark-btn').forEach(function (btn) {
        var link = btn.getAttribute('data-link');
        if (PulsePointBookmarks && PulsePointBookmarks.isSaved(link)) {
            btn.classList.add('saved');
            btn.setAttribute('aria-label', 'Remove from saved');
        }
        btn.addEventListener('click', function (e) {
            e.stopPropagation();
            e.preventDefault();
            var article = {
                title: btn.getAttribute('data-title'),
                link: btn.getAttribute('data-link'),
                source: btn.getAttribute('data-source'),
                summary: btn.getAttribute('data-summary')
            };
            var saved = PulsePointBookmarks.toggle(article);
            if (saved) {
                btn.classList.add('saved');
                btn.setAttribute('aria-label', 'Remove from saved');
            } else {
                btn.classList.remove('saved');
                btn.setAttribute('aria-label', 'Save article');
            }
        });
    });

    var urlParams = new URLSearchParams(window.location.search);
    if (urlParams.get('view') === 'saved') {
        var saved = PulsePointBookmarks ? PulsePointBookmarks.getAll() : [];
        var savedLinks = saved.map(function (a) { return a.link; });

        articleItems.forEach(function (item) {
            item.style.display = 'none';
        });
        articleItems.forEach(function (item) {
            var cards = item.querySelectorAll('.bookmark-btn');
            if (cards.length > 0) {
                var link = cards[0].getAttribute('data-link');
                if (savedLinks.indexOf(link) >= 0) {
                    item.style.display = '';
                }
            }
        });

        articleCount.textContent = 'Saved articles';
        document.getElementById('searchInput').style.display = 'none';
        document.querySelector('.search-wrapper').style.display = 'none';
        document.querySelector('.search-meta').style.display = 'none';
        document.getElementById('sourceChips').style.display = 'none';

        if (saved.length === 0) {
            document.getElementById('noResults').style.display = 'flex';
            document.getElementById('noResults').querySelector('h3').textContent = 'No saved articles';
            document.getElementById('noResults').querySelector('p').textContent = 'Click the bookmark icon on any article to save it for later.';
            document.getElementById('noResults').querySelector('button').style.display = 'none';
        }

        var unsaveAllBtn = document.createElement('button');
        unsaveAllBtn.className = 'chip-action';
        unsaveAllBtn.textContent = 'Unsave All';
        unsaveAllBtn.style.marginBottom = '1rem';
        unsaveAllBtn.addEventListener('click', function () {
            PulsePointBookmarks.removeAll();
            location.reload();
        });
        var searchContainer = document.querySelector('.search-container');
        searchContainer.appendChild(unsaveAllBtn);

        var backBtn = document.createElement('a');
        backBtn.href = '/feed';
        backBtn.className = 'chip-action';
        backBtn.textContent = '\u2190 Back to feed';
        backBtn.style.marginBottom = '1rem';
        backBtn.style.marginLeft = '0.5rem';
        searchContainer.appendChild(backBtn);
    }

    (function () {
        var pulling = false;
        var startY = 0;
        var pullEl = document.createElement('div');
        pullEl.style.cssText = 'text-align:center;padding:0.5rem;font-size:0.8rem;color:var(--color-text-muted);display:none;';
        pullEl.textContent = '\u2193 Pull to refresh';
        var searchContainer = document.querySelector('.search-container');
        searchContainer.parentNode.insertBefore(pullEl, searchContainer);

        document.addEventListener('touchstart', function (e) {
            startY = e.touches[0].clientY;
        }, { passive: true });

        document.addEventListener('touchmove', function (e) {
            if (window.scrollY === 0) {
                var pull = e.touches[0].clientY - startY;
                if (pull > 30) {
                    pullEl.style.display = 'block';
                    pulling = true;
                }
            }
        }, { passive: true });

        document.addEventListener('touchend', function (e) {
            // Read the end position from this event. The previous version
            // registered a second touchend listener to capture it, which
            // only fires on the next touch, so the threshold never passed.
            if (pulling && window.scrollY === 0 &&
                (e.changedTouches[0].clientY - startY) > 60) {
                pullEl.textContent = 'Refreshing...';
                location.reload();
                return;
            }

            pullEl.style.display = 'none';
            pulling = false;
        });
    })();
});

// Auto-refresh every 5 minutes
setTimeout(function () {
    location.reload();
}, 300000);
