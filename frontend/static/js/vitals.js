/** Service worker registration and the performance beacon. */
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

// Performance monitoring script - loads after page content
window.addEventListener('load', function () {
    setTimeout(function () {
        try {
            // Track basic performance metrics
            const navigation = performance.getEntriesByType('navigation')[0];
            const paintEntries = performance.getEntriesByType('paint');

            const metrics = {
                // Basic timing metrics
                domContentLoaded: Math.round(navigation.domContentLoadedEventEnd - navigation.domContentLoadedEventStart),
                loadComplete: Math.round(navigation.loadEventEnd - navigation.loadEventStart),
                firstPaint: Math.round(paintEntries[0]?.startTime || 0),
                firstContentfulPaint: Math.round(paintEntries[1]?.startTime || 0),

                // Resource timing
                totalResources: performance.getEntriesByType('resource').length,
                slowResources: performance.getEntriesByType('resource').filter(r => r.duration > 1000).length,

                // Navigation timing
                dnsLookup: Math.round(navigation.domainLookupEnd - navigation.domainLookupStart),
                tcpConnect: Math.round(navigation.connectEnd - navigation.connectStart),
                serverResponse: Math.round(navigation.responseEnd - navigation.requestStart),

                // Page info
                userAgent: navigator.userAgent.substring(0, 100),
                viewport: {
                    width: window.innerWidth,
                    height: window.innerHeight
                }
            };

            // Simple Core Web Vitals tracking (basic implementation)
            let lcpValue = 0;
            let clsValue = 0;

            // Largest Contentful Paint (simplified)
            if ('PerformanceObserver' in window) {
                try {
                    const observer = new PerformanceObserver(list => {
                        const entries = list.getEntries();
                        lcpValue = Math.round(entries[entries.length - 1]?.startTime || 0);
                    });
                    observer.observe({ entryTypes: ['largest-contentful-paint'] });

                    setTimeout(() => {
                        metrics.lcp = lcpValue;
                        sendMetrics(metrics);
                    }, 2000);
                } catch (e) {
                    sendMetrics(metrics);
                }
            } else {
                sendMetrics(metrics);
            }
        } catch (e) {
            console.log('Performance monitoring error:', e);
        }
    }, 1000);
});

function sendMetrics(metrics) {
    // Send metrics to server (non-blocking)
    // Use fetch with keepalive as a modern replacement for sendBeacon
    // This ensures correct Content-Type headers are sent
    fetch('/api/performance/vitals', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify(metrics),
        keepalive: true
    }).catch(err => {
        console.log('Error sending metrics:', err);
    });

    // Log to console for debugging
    console.log('PulsePoint Performance Metrics:', metrics);
}
