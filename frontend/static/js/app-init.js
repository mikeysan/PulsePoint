/** Page chrome: the theme toggle, the refresh button, async styles. */

// Stylesheets marked media="print" stay off the critical path while the
// page parses, then get promoted here. This replaces an inline
// onload="this.media='all'", which script-src forbids.
document.querySelectorAll('link[data-async-style]').forEach(link => {
    if (link.sheet) {
        link.media = 'all';
    } else {
        link.addEventListener('load', () => { link.media = 'all'; });
    }
});

document.addEventListener('DOMContentLoaded', function () {
    const themeToggle = document.getElementById('themeToggle');
    if (themeToggle) {
        themeToggle.addEventListener('click', window.PulsePointTheme.cycle);
    }

    const refreshBtn = document.getElementById('refreshBtn');
    if (refreshBtn) {
        refreshBtn.addEventListener('click', function () {
            window.location.reload();
        });
    }
});
