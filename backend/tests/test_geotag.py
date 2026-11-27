"""
Tests for matching stories to the countries they mention.

Attribution is deliberately conservative: case-sensitive, whole-word, and
silent on stories that name so many countries they are roundups rather than
reports about a place.
"""
from app.services.geotag import tag


def test_matches_a_country_by_name():
    assert '643' in tag('Russia signals new talks')


def test_matches_a_demonym():
    """'Russian casualties' is the common form; bare-name matching missed it."""
    assert '643' in tag('Russian casualties mount near the border')


def test_matches_a_capital():
    assert '643' in tag('Officials in Moscow deny the report')


def test_is_case_sensitive():
    """Lowercase 'us' is the pronoun, not the country."""
    assert '840' not in tag('the minister told us the talks had failed')
    assert '840' in tag('US raises tariffs')


def test_matches_whole_words_only():
    assert '364' not in tag('The iranian-adjacent IRANIANS word Iranianism')
    assert tag('Chadwick Boseman retrospective') == []


def test_terms_with_regex_metacharacters_match_literally():
    """Twelve gazetteer terms carry a dot ('U.S.', 'S. Sudan', 'Bosnia and
    Herz.'). Unescaped, 'U.S.' is U-any-S-any and matches 'UXSX'."""
    assert '840' not in tag('UXSX summit opens')
    assert '840' in tag('U.S. officials confirmed the move')


def test_a_roundup_mentioning_many_countries_is_attributed_to_none():
    text = 'Russia, China, France, Germany, Japan and Brazil meet'
    assert tag(text) == []


def test_exactly_five_countries_still_counts():
    text = 'Russia, China, France, Germany and Japan meet'
    assert len(tag(text)) == 5


def test_empty_and_missing_text_return_nothing():
    """A story with no summary must not raise."""
    assert tag('') == []
    assert tag(None) == []


def test_returns_each_country_once_however_many_terms_hit():
    assert tag('Russia and Moscow and Russian forces').count('643') == 1
