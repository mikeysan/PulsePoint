/** Render the sources table's timestamps as elapsed time. */
document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('.sources-table time[data-timestamp]')
        .forEach(function (el) {
            el.textContent = window.PulsePointTime.formatRelativeTime(
                el.getAttribute('data-timestamp')
            );
        });
});
