#!/usr/bin/env python3
"""
Build data/gazetteer.json from the world-atlas TopoJSON.

What it does:
- reads the same countries-110m atlas the globe renders
- keeps the geometries that carry an ISO numeric id
- names each country, preferring a readable form over the atlas abbreviation
- attaches demonyms and capitals for high-traffic countries
- writes data/gazetteer.json

Run it when the atlas version or the curated terms change. It reads the
vendored copy under frontend/static/vendor, so it needs no network; pass
--fetch to pull a fresh atlas from upstream instead.

Usage:
    python scripts/build_gazetteer.py [--fetch]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import requests

# Allow running from project root without packaging changes
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

ATLAS_URL = "https://unpkg.com/world-atlas@2.0.2/countries-110m.json"
VENDORED_ATLAS = (
    PROJECT_ROOT.parent / "frontend" / "static" / "vendor" / "countries-110m.json"
)
OUTPUT_FILE = PROJECT_ROOT / "data" / "gazetteer.json"
DEFAULT_TIMEOUT = 30

# Natural Earth abbreviates names for map labels. These read badly as a
# drawer title, so the readable form wins. Taken from the COUNTRY_NAMES
# table this replaces, with 624 corrected: it said Timor-Leste, but 624 is
# Guinea-Bissau, so that country was mislabelled on hover.
DISPLAY_NAMES = {
    '070': 'Bosnia and Herzegovina', '090': 'Solomon Islands',
    '140': 'Central African Republic', '203': 'Czech Republic',
    '214': 'Dominican Republic', '238': 'Falkland Islands',
    '384': 'Ivory Coast', '624': 'Guinea-Bissau',
    '728': 'South Sudan', '748': 'Eswatini', '840': 'United States',
    # Natural Earth abbreviates these for map labels too, which spec 1a
    # says is not what the UI should show. They also feed the matcher:
    # the full forms are what let arbitration prefer them over Congo,
    # Guinea and Sahara.
    '180': 'DR Congo', '226': 'Equatorial Guinea',
    '260': 'French Southern and Antarctic Lands', '732': 'Western Sahara',
}

# Demonyms, capitals and major cities for the countries that carry most of
# the coverage. Bare names alone attributed 12% of stories; these lift it to
# 46%. No leader names: they lift recall too, and rot fastest.
CURATED_TERMS = {
    '180': ['Democratic Republic of Congo', 'DRC'],  # DR Congo
    '004': ['Afghan', 'Kabul'],  # Afghanistan
    '036': ['Australian', 'Canberra', 'Sydney'],  # Australia
    '050': ['Bangladeshi', 'Dhaka'],  # Bangladesh
    '076': ['Brazilian', 'Brasilia'],  # Brazil
    '124': ['Canadian', 'Canadians', 'Ottawa', 'Toronto'],  # Canada
    '144': ['Sri Lankan', 'Colombo'],  # Sri Lanka
    '156': ['Chinese', 'Beijing'],  # China
    '231': ['Ethiopian', 'Addis Ababa'],  # Ethiopia
    '250': ['French', 'Paris'],  # France
    '275': ['Palestinian', 'Palestinians', 'Gaza', 'Hamas', 'West Bank'],  # Palestine
    '276': ['German', 'Germans', 'Berlin'],  # Germany
    '288': ['Ghanaian', 'Accra'],  # Ghana
    '356': ['Indian', 'Indians', 'Delhi', 'New Delhi', 'Mumbai'],  # India
    '360': ['Indonesian', 'Jakarta'],  # Indonesia
    '364': ['Iranian', 'Iranians', 'Tehran'],  # Iran
    '368': ['Iraqi', 'Baghdad'],  # Iraq
    '372': ['Irish', 'Dublin'],  # Ireland
    '376': ['Israeli', 'Israelis', 'Tel Aviv', 'Jerusalem', 'IDF'],  # Israel
    '380': ['Italian', 'Rome'],  # Italy
    '392': ['Japanese', 'Tokyo'],  # Japan
    '404': ['Kenyan', 'Kenyans', 'Nairobi'],  # Kenya
    '408': ['North Korean', 'North Koreans', 'Pyongyang'],  # North Korea
    '410': ['Korean', 'South Korean', 'South Koreans', 'Seoul'],  # South Korea
    '422': ['Lebanese', 'Beirut', 'Hezbollah'],  # Lebanon
    '484': ['Mexican', 'Mexico City'],  # Mexico
    '528': ['Dutch', 'Amsterdam', 'Hague'],  # Netherlands
    '566': ['Nigerian', 'Nigerians', 'Abuja', 'Lagos'],  # Nigeria
    '586': ['Pakistani', 'Islamabad', 'Karachi'],  # Pakistan
    '608': ['Filipino', 'Manila'],  # Philippines
    '616': ['Polish', 'Warsaw'],  # Poland
    '634': ['Qatari', 'Doha'],  # Qatar
    '643': ['Russian', 'Russians', 'Moscow', 'Kremlin'],  # Russia
    '682': ['Saudi', 'Riyadh'],  # Saudi Arabia
    '704': ['Vietnamese', 'Hanoi'],  # Vietnam
    '710': ['South African', 'Johannesburg', 'Pretoria', 'Cape Town'],  # South Africa
    '724': ['Spanish', 'Madrid', 'Barcelona'],  # Spain
    '728': ['South Sudanese'],  # South Sudan
    '729': ['Sudanese', 'Khartoum'],  # Sudan
    '752': ['Swedish', 'Stockholm'],  # Sweden
    '756': ['Swiss', 'Geneva', 'Zurich'],  # Switzerland
    '760': ['Syrian', 'Damascus'],  # Syria
    '764': ['Thai', 'Bangkok'],  # Thailand
    '784': ['Emirati', 'Dubai', 'Abu Dhabi'],  # United Arab Emirates
    '792': ['Turkish', 'Ankara', 'Istanbul'],  # Turkey
    '804': ['Ukrainian', 'Ukrainians', 'Kyiv', 'Kiev'],  # Ukraine
    '818': ['Egyptian', 'Cairo'],  # Egypt
    '826': ['UK', 'U.K.', 'British', 'Britain', 'Briton', 'Britons', 'London', 'Westminster', 'Northern Ireland'],  # United Kingdom
    '840': ['US', 'U.S.', 'USA', 'American', 'Americans', 'Washington', 'White House', 'Pentagon'],  # United States of America
    '862': ['Venezuelan', 'Caracas'],  # Venezuela
    '887': ['Yemeni', 'Houthi', 'Houthis'],  # Yemen
}

def load_atlas() -> dict[str, Any]:
    """Read the country TopoJSON the globe renders, from this project."""
    with VENDORED_ATLAS.open("r", encoding="utf-8") as f:
        return json.load(f)


def fetch_atlas(timeout: int = DEFAULT_TIMEOUT) -> dict[str, Any]:
    """Pull a fresh atlas from upstream. Only with --fetch."""
    response = requests.get(
        ATLAS_URL,
        timeout=timeout,
        headers={"User-Agent": "PulsePointGazetteerBuilder/1.0"},
    )
    response.raise_for_status()
    return response.json()


def build_entries(atlas: dict[str, Any]) -> list[dict[str, Any]]:
    """
    One entry per country that can be joined to a rendered polygon.

    Features without an id (N. Cyprus, Somaliland, Kosovo) are skipped: the
    choropleth joins on that id, so they could never be filled.
    """
    entries = []

    for geometry in atlas["objects"]["countries"]["geometries"]:
        iso_numeric = geometry.get("id")
        if not iso_numeric:
            continue

        atlas_name = geometry["properties"]["name"]
        display_name = DISPLAY_NAMES.get(iso_numeric, atlas_name)

        terms = [display_name]
        if atlas_name != display_name:
            terms.append(atlas_name)
        terms.extend(CURATED_TERMS.get(iso_numeric, []))

        entries.append({
            "iso_numeric": iso_numeric,
            "atlas_name": atlas_name,
            "display_name": display_name,
            "terms": terms,
        })

    entries.sort(key=lambda e: e["iso_numeric"])
    return entries


def main() -> int:
    from_upstream = "--fetch" in sys.argv

    try:
        if from_upstream:
            print(f"Fetching {ATLAS_URL} ...")
            atlas = fetch_atlas()
        else:
            print(f"Reading {VENDORED_ATLAS.relative_to(PROJECT_ROOT.parent)} ...")
            atlas = load_atlas()
    except requests.RequestException as exc:
        print(f"[FAIL] Could not fetch the atlas: {exc}")
        return 1
    except OSError as exc:
        print(f"[FAIL] Could not read the vendored atlas: {exc}")
        return 1

    entries = build_entries(atlas)

    if not entries:
        print("[FAIL] Atlas carried no countries with an id.")
        return 1

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_FILE.open("w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2, ensure_ascii=False)
        f.write("\n")

    curated = sum(1 for e in entries if e["iso_numeric"] in CURATED_TERMS)
    print(f"\nWrote {OUTPUT_FILE.relative_to(PROJECT_ROOT)}")
    print(f"Countries: {len(entries)}")
    print(f"With curated terms: {curated}")
    print(f"Renamed from atlas form: {len(DISPLAY_NAMES)}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
