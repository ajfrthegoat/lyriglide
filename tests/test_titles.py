from __future__ import annotations

import pytest

from lyricsync.titles import CleanTitle, clean_artist, clean_track


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("505 (Official Video)", "505"),
        ("505 [Official Music Video]", "505"),
        ("505 (Lyrics)", "505"),
        ("505 [Lyrics]", "505"),
        ("505 (Official Audio)", "505"),
        ("505 (Official Lyric Video)", "505"),
        ("505 (Lyric Video)", "505"),
        ("505 (Visualizer)", "505"),
        ("505 (Official Visualizer)", "505"),
        ("505 [HD]", "505"),
        ("505 (4K)", "505"),
        ("505 (Official 4K Video)", "505"),
        ("505 (Official Video) [Lyrics] [HD]", "505"),
        ("505 (Official Music Video) (Explicit)", "505"),
        ("505 (M/V)", "505"),
        ("505 (with lyrics)", "505"),
        ("505 (Official Video) - HD", "505"),
        ("505 (Official Video) - Official Video", "505"),
        ("505 (2011 Remaster)", "505"),
        ("505 (Remastered 2011)", "505"),
        ("505 (Digitally Remastered)", "505"),
        ("505 - Official Video", "505"),
        ("505 | Lyrics", "505"),
        ("505 - HD", "505"),
        ("505 - Remastered 2011", "505"),
        ("505 - 2011 Remaster", "505"),
    ],
)
def test_presentation_noise_is_removed(raw: str, expected: str) -> None:
    assert clean_track(raw).title == expected


@pytest.mark.parametrize(
    "raw",
    [
        "505 (Live)",
        "505 (Live at Wembley)",
        "505 (Acoustic)",
        "505 (Remix)",
        "505 (feat. Guest)",
        "505 (Full Album)",
        "505 (Official Live Video)",
        "505 (Don't Fear) The Reaper",
        "Video Games",
        "The Official Story",
    ],
)
def test_meaningful_tags_and_words_are_preserved(raw: str) -> None:
    assert clean_track(raw).title == raw


def test_noise_tag_removed_but_live_tag_preserved() -> None:
    assert clean_track("505 (Official Video) [Live]").title == "505 [Live]"


def test_parenthesised_song_title_is_not_treated_as_a_tag() -> None:
    assert clean_track("(Don't Fear) The Reaper", "Blue Oyster Cult") == CleanTitle(
        "(Don't Fear) The Reaper", "Blue Oyster Cult"
    )


class TestArtistSongSplit:
    def test_split_without_artist(self) -> None:
        assert clean_track("Arctic Monkeys - 505 (Official Video)") == CleanTitle(
            "505", "Arctic Monkeys"
        )

    def test_split_with_matching_artist(self) -> None:
        assert clean_track(
            "Arctic Monkeys - 505 (Official Music Video)", "Arctic Monkeys"
        ) == CleanTitle("505", "Arctic Monkeys")

    def test_split_ignores_artist_case_and_punctuation(self) -> None:
        assert clean_track("AC/DC - Back in Black", "ac dc") == CleanTitle(
            "Back in Black", "AC/DC"
        )

    def test_split_accepts_leading_the_in_artist(self) -> None:
        assert clean_track("Beatles - Yesterday", "The Beatles") == CleanTitle(
            "Yesterday", "The Beatles"
        )

    def test_split_strips_topic_from_channel(self) -> None:
        assert clean_track(
            "Arctic Monkeys - 505 [Lyrics]", "Arctic Monkeys - Topic"
        ) == CleanTitle("505", "Arctic Monkeys")

    def test_split_with_vevo_channel(self) -> None:
        assert clean_track(
            "Taylor Swift - Blank Space (Official Video)", "TaylorSwiftVEVO"
        ) == CleanTitle("Blank Space", "Taylor Swift")

    def test_split_with_official_channel(self) -> None:
        assert clean_track(
            "Arctic Monkeys - 505 (Official Video)", "Arctic Monkeys Official"
        ) == CleanTitle("505", "Arctic Monkeys")

    def test_split_with_label_channel(self) -> None:
        assert clean_track(
            "Radiohead - Creep (Official Video)", "XL Recordings"
        ) == CleanTitle("Creep", "Radiohead")

    def test_split_with_generic_youtube_artist(self) -> None:
        assert clean_track("Arctic Monkeys - 505", "YouTube Music") == CleanTitle(
            "505", "Arctic Monkeys"
        )

    @pytest.mark.parametrize("dash", ["-", "\u2013", "\u2014"])
    def test_split_supports_unicode_dashes(self, dash: str) -> None:
        assert clean_track(f"Arctic Monkeys {dash} 505") == CleanTitle(
            "505", "Arctic Monkeys"
        )

    def test_hyphenated_words_are_not_split(self) -> None:
        assert clean_track("Twenty-One Pilots - Stressed Out") == CleanTitle(
            "Stressed Out", "Twenty-One Pilots"
        )

    def test_existing_artist_is_kept_for_version_suffix(self) -> None:
        assert clean_track("505 - Live", "Arctic Monkeys") == CleanTitle(
            "505 - Live", "Arctic Monkeys"
        )

    def test_existing_artist_is_kept_for_subtitle(self) -> None:
        assert clean_track(
            "Shine On You Crazy Diamond - Parts I-V", "Pink Floyd"
        ) == CleanTitle("Shine On You Crazy Diamond - Parts I-V", "Pink Floyd")

    def test_version_suffix_is_not_split_without_artist(self) -> None:
        assert clean_track("505 - Live") == CleanTitle("505 - Live", "")
        assert clean_track("505 - Remix") == CleanTitle("505 - Remix", "")

    def test_split_keeps_trailing_version_on_song(self) -> None:
        assert clean_track("Arctic Monkeys - 505 - Live") == CleanTitle(
            "505 - Live", "Arctic Monkeys"
        )

    def test_split_keeps_trailing_version_when_artist_matches(self) -> None:
        assert clean_track(
            "Arctic Monkeys - 505 - Live", "Arctic Monkeys - Topic"
        ) == CleanTitle("505 - Live", "Arctic Monkeys")

    def test_matching_artist_splits_even_when_song_starts_with_version_word(self) -> None:
        assert clean_track("Artist - Live Forever", "Artist") == CleanTitle(
            "Live Forever", "Artist"
        )

    def test_split_keeps_featured_artist_on_song(self) -> None:
        assert clean_track(
            "Artist - Song (feat. Guest) (Official Video)", "Artist - Topic"
        ) == CleanTitle("Song (feat. Guest)", "Artist")


class TestArtistCleaning:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Arctic Monkeys - Topic", "Arctic Monkeys"),
            ("Arctic Monkeys \u2013 Topic", "Arctic Monkeys"),
            ("Arctic Monkeys \u2014 Topic", "Arctic Monkeys"),
            ("arctic monkeys - topic", "arctic monkeys"),
            ("Arctic Monkeys -  Topic ", "Arctic Monkeys"),
            ("Arctic Monkeys - Topic - Topic", "Arctic Monkeys"),
        ],
    )
    def test_topic_suffix_is_stripped(self, raw: str, expected: str) -> None:
        assert clean_artist(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        ["Topic", "Unknown", "Unknown Artist", "Various Artists", "YouTube", "YouTube Music", "VA", ""],
    )
    def test_generic_artists_become_empty(self, raw: str) -> None:
        assert clean_artist(raw) == ""

    def test_regular_artist_is_preserved(self) -> None:
        assert clean_artist("  Arctic   Monkeys ") == "Arctic Monkeys"
        assert clean_artist("Simon & Garfunkel") == "Simon & Garfunkel"

    def test_topic_artist_without_title_prefix(self) -> None:
        assert clean_track("505 [Official Audio]", "Arctic Monkeys - Topic") == CleanTitle(
            "505", "Arctic Monkeys"
        )

    def test_empty_artist_stays_empty(self) -> None:
        assert clean_track("505 (Official Video)") == CleanTitle("505", "")


def test_whitespace_zero_width_and_bom_are_cleaned() -> None:
    raw = "\ufeff  Arctic   Monkeys  -\u00a0 505 \u200b (Official Video) [HD] "
    assert clean_track(raw) == CleanTitle("505", "Arctic Monkeys")


def test_title_is_trimmed_after_removing_tag() -> None:
    assert clean_track("Song - (Official Video)", "Artist").title == "Song"
    assert clean_track("  Song   (Lyrics)  ", "Artist").title == "Song"


def test_empty_or_entirely_noisy_title_falls_back() -> None:
    assert clean_track("", "") == CleanTitle("Unknown title", "")
    assert clean_track("(Official Video)", "Artist") == CleanTitle(
        "Unknown title", "Artist"
    )


def test_song_title_with_separator_but_no_artist_is_not_mangled() -> None:
    title = clean_track("Part I - Part II")
    assert title.title == "Part II"
    assert title.artist == "Part I"
