/**
 * Service worker registration.
 *
 * Its own file because both pages need it and the globe does not
 * extend base.html. Living in app-init.js meant the landing page —
 * which is also the manifest's start_url — never registered, so a
 * visitor who only ever opened the globe got no offline support.
 */
// Service Worker Registration
if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
        navigator.serviceWorker.register('/sw.js')
            .then(registration => {
                console.log('ServiceWorker registration successful with scope: ', registration.scope);
            })
            .catch(err => {
                console.log('ServiceWorker registration failed: ', err);
            });
    });
}
