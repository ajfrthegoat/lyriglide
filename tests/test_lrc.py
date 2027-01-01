from __future__ import annotations

import pytest

from lyricsync.lrc import (
    LyricLine,
    format_timestamp,
    parse_lrc,
    split_plain_lyrics,
)


def test_parses_two_digit_fraction() -> None:
    assert parse_lrc("[00:12.98] I'm going back to 505") == [
        LyricLine(12.98, "I'm going back to 505")
    ]


def test_parses_three_digit_fraction() -> None:
    lines = parse_lrc("[01:02.345]Hello")
    assert len(lines) == 1
    assert lines[0].time == pytest.approx(62.345)
    assert lines[0].text == "Hello"


@pytest.mark.parametrize(
    ("fraction", "expected"),
    [("5", 0.5), ("50", 0.5), ("500", 0.5), ("05", 0.05), ("005", 0.005), ("999", 0.999)],
)
def test_fraction_width_is_interpreted_correctly(fraction: str, expected: float) -> None:
    lines = parse_lrc(f"[00:01.{fraction}]Line")
    assert lines[0].time == pytest.approx(1.0 + expected)


def test_fraction_is_optional() -> None:
    assert parse_lrc("[01:02]No fraction") == [LyricLine(62.0, "No fraction")]


def test_colon_fraction_separator_is_accepted() -> None:
    lines = parse_lrc("[00:07:25]Variant")
    assert lines[0].time == pytest.approx(7.25)


def test_minutes_can_exceed_sixty() -> None:
    lines = parse_lrc("[75:03.50]Long track")
    assert lines[0].time == pytest.approx(4503.5)


def test_multiple_timestamps_on_one_line_produce_multiple_entries() -> None:
    lines = parse_lrc("[00:10.00][01:20.50]Chorus")
    assert lines == [LyricLine(10.0, "Chorus"), LyricLine(80.5, "Chorus")]


def test_multiple_timestamps_may_be_separated_by_spaces() -> None:
    lines = parse_lrc("[00:10.00]  [00:20.00]  Repeated")
    assert [line.time for line in lines] == [10.0, 20.0]
    assert [line.text for line in lines] == ["Repeated", "Repeated"]


def test_lines_are_sorted_by_time_but_duplicate_times_keep_input_order() -> None:
    raw = "\n".join(
        [
            "[00:30.00]Third",
            "[00:10.00]First",
            "[00:20.00]Second A",
            "[00:20.00]Second B",
        ]
    )
    assert parse_lrc(raw) == [
        LyricLine(10.0, "First"),
        LyricLine(20.0, "Second A"),
        LyricLine(20.0, "Second B"),
        LyricLine(30.0, "Third"),
    ]


def test_crlf_and_utf8_bom_are_handled() -> None:
    raw = "\ufeff[00:01.00]First\r\n[00:02.50]Second\r\n"
    assert parse_lrc(raw) == [LyricLine(1.0, "First"), LyricLine(2.5, "Second")]


def test_metadata_tags_and_untimed_lines_are_ignored() -> None:
    raw = "\n".join(
        [
            "[ar:Arctic Monkeys]",
            "[ti:505]",
            "[al:Favourite Worst Nightmare]",
            "[offset:+500]",
            "[length:04:13]",
            "Plain text without a timestamp",
            "[00:05.00]Real lyric",
        ]
    )
    assert parse_lrc(raw) == [LyricLine(5.0, "Real lyric")]


def test_empty_and_timestamp_only_lines_are_skipped() -> None:
    raw = "\n".join(
        [
            "",
            "   ",
            "[00:01.00]",
            "[00:02.00]   ",
            "[00:03.00][00:04.00]",
            "[00:05.00]Actual line",
        ]
    )
    assert parse_lrc(raw) == [LyricLine(5.0, "Actual line")]


@pytest.mark.parametrize(
    "raw",
    [
        "[00:60.00]Seconds out of range",
        "[00:12.1234]Too many fraction digits",
        "[-01:02.00]Negative minutes",
        "[aa:bb.cc]Not numbers",
        "[00:12.00A trailing bracket is missing",
        "[00:12.00] [broken] Still has a valid leading tag",  # valid, asserted separately
    ],
)
def test_malformed_timestamps_do_not_crash(raw: str) -> None:
    lines = parse_lrc(raw)
    if raw.startswith("[00:12.00] [broken]"):
        assert lines == [LyricLine(12.0, "[broken] Still has a valid leading tag")]
    else:
        assert lines == []


def test_inline_word_sync_tags_are_stripped_from_text() -> None:
    raw = "[00:10.00]<00:10.00>Hello <00:10.45>world"
    assert parse_lrc(raw) == [LyricLine(10.0, "Hello world")]


def test_text_is_trimmed_but_internal_spacing_is_kept() -> None:
    raw = "[00:01.00]   Hello   beautiful   world   "
    assert parse_lrc(raw)[0].text == "Hello   beautiful   world"


def test_later_inline_timestamp_is_not_treated_as_a_line_timestamp() -> None:
    raw = "Hello [00:10.00] world"
    assert parse_lrc(raw) == []


def test_empty_input_returns_empty_list() -> None:
    assert parse_lrc(None) == []
    assert parse_lrc("") == []


def test_split_plain_lyrics_handles_blank_lines_and_crlf() -> None:
    raw = "\ufeffFirst line\r\n\r\n  Second line  \r\n   \nThird line\rFourth line\r\n"
    assert split_plain_lyrics(raw) == [
        "First line",
        "Second line",
        "Third line",
        "Fourth line",
    ]


def test_split_plain_lyrics_empty_input() -> None:
    assert split_plain_lyrics(None) == []
    assert split_plain_lyrics("  \n\n ") == []


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, "00:00.00"),
        (12.98, "00:12.98"),
        (62.345, "01:02.35"),
        (59.999, "01:00.00"),
        (4503.5, "75:03.50"),
    ],
)
def test_format_timestamp(seconds: float, expected: str) -> None:
    assert format_timestamp(seconds) == expected


def test_format_timestamp_without_centiseconds() -> None:
    assert format_timestamp(62.9, centiseconds=False) == "01:02"
    assert format_timestamp(4503.5, centiseconds=False) == "75:03"
