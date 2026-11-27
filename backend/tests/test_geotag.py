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


class TestNeighbourConfusion:
    """A country name contained inside its neighbour's must not steal the
    story. Putting a country on the globe that nothing was written about is
    the failure mode this whole feature is meant to avoid.
    """

    def test_north_korean_is_not_south_korea(self):
        """'North Korean' is the standard headline form, and 'Korean'
        matches inside it."""
        assert tag('North Korean troops in Russia') == ['408', '643']

    def test_north_koreans_reaches_north_korea(self):
        assert '408' in tag('North Koreans fled south')

    def test_south_sudanese_is_not_sudan(self):
        assert tag('South Sudanese refugees cross the border') == ['728']

    def test_south_sudan_does_not_also_count_sudan(self):
        assert tag('South Sudan signs a peace deal') == ['728']

    def test_northern_ireland_is_not_ireland(self):
        assert tag('Northern Ireland protocol talks resume') == ['826']

    def test_equatorial_guinea_is_not_guinea(self):
        assert tag('Equatorial Guinea names a new cabinet') == ['226']

    def test_dr_congo_is_not_congo(self):
        assert tag('Democratic Republic of Congo clashes') == ['180']

    def test_papua_new_guinea_is_not_guinea(self):
        assert tag('Papua New Guinea landslide') == ['598']

    def test_guinea_bissau_is_not_guinea(self):
        assert tag('Guinea-Bissau holds elections') == ['624']

    def test_a_standalone_neighbour_still_counts(self):
        """Arbitration must not silence the shorter name on its own."""
        assert set(tag('Guinea and Papua New Guinea both reported cases')) == {
            '324', '598'
        }
