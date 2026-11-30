"""
Per-country details for the countries PulsePoint has feeds for.

Its own module because both the aggregator and feed_health need it,
and having the lower-level one import from the higher-level one made
a cycle. Hand-maintained: roughly 2024 estimates, plus the ISO numeric
the globe joins against the atlas with.
"""
from typing import Any, Dict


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
