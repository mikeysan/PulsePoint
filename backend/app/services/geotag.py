"""
Match story text to the countries it mentions.

Attribution is by mention, not by publisher: a BBC story about Kyiv belongs
to Ukraine here, though the feed is British. Matching is deliberately
conservative, because a false attribution puts a country on the globe that
nothing was written about.
"""
import logging
import re

from utils.gazetteer_loader import load_gazetteer

logger = logging.getLogger(__name__)

# A story naming more than this many countries is a roundup — "Russia,
# China, France, Germany, Japan and Brazil meet" is not a report about any
# of them — and is attributed to none. Measured against a live payload,
# this excluded 5 stories in 318.
ROUNDUP_THRESHOLD = 5


def _bounded(term: str) -> str:
    """
    Escape a term and fence it with word boundaries where they can hold.

    `\\b` needs a word character on one side, so a term that ends in
    punctuation ("U.S.", "S. Sudan") cannot take a trailing boundary: the
    gap between "." and a following space is not a boundary, and the term
    would never match. Escaping matters for the same terms — unescaped,
    "U.S." is U-any-S-any and matches "UXSX".
    """
    pattern = re.escape(term)

    if term[:1].isalnum():
        pattern = r'\b' + pattern
    if term[-1:].isalnum():
        pattern = pattern + r'\b'

    return pattern


def _compile_patterns():
    """One pattern per country, alternating its terms. Compiled once."""
    patterns = {}

    for entry in load_gazetteer():
        # Longest first: alternation is first-match-wins, so this keeps the
        # fuller name winning if a caller ever needs the matched text.
        terms = sorted(entry['terms'], key=len, reverse=True)
        patterns[entry['iso_numeric']] = re.compile(
            '|'.join(_bounded(term) for term in terms)
        )

    return patterns


# Case-sensitive by design. Country names and demonyms are proper nouns in
# news prose, so case alone separates the country "US" from the pronoun
# "us" — cheaper and more accurate than a hand-tuned ambiguity stoplist.
_PATTERNS = _compile_patterns()

logger.info("Gazetteer compiled: %d country patterns", len(_PATTERNS))


def tag(text):
    """
    Countries mentioned in a piece of story text.

    Args:
        text (str): Title and summary, or None

    Returns:
        list[str]: ISO numeric country ids, empty when nothing matched or
            the text reads as a roundup
    """
    if not text:
        return []

    matched = [iso for iso, pattern in _PATTERNS.items() if pattern.search(text)]

    if len(matched) > ROUNDUP_THRESHOLD:
        return []

    return matched
