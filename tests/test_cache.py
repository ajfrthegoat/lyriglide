from __future__ import annotations

import json

from lyriglide.cache import LyricsCache, cache_key, default_cache_root
from lyriglide.lrclib import LyricsRecord


def make_record(**overrides: object) -> LyricsRecord:
    payload: dict[str, object] = {
        "id": 185385,
        "trackName": "505",
        "artistName": "Arctic Monkeys",
        "albumName": "Favourite Worst Nightmare",
        "duration": 253,
        "instrumental": False,
        "syncedLyrics": "[00:12.98]I'm going back to 505",
        "plainLyrics": "I'm going back to 505",
        "source": "get",
    }
    payload.update(overrides)
    return LyricsRecord.from_cache_dict(payload)


def test_roundtrip_synced_record(tmp_path) -> None:
    cache = LyricsCache(tmp_path)
    record = make_record()

    assert cache.get("505", "Arctic Monkeys", 253.6) is None
    assert cache.put("505", "Arctic Monkeys", 253.6, record) is True

    loaded = cache.get("505", "Arctic Monkeys", 253.6)
    assert loaded == record
    assert list(cache.directory.glob("*.json"))  # stored below <root>/v1/lyrics


def test_roundtrip_plain_and_instrumental_records(tmp_path) -> None:
    cache = LyricsCache(tmp_path)
    plain = make_record(
        id=1, syncedLyrics=None, plainLyrics="Line one\nLine two", source="search"
    )
    instrumental = make_record(
        id=2,
        syncedLyrics=None,
        plainLyrics=None,
        instrumental=True,
        source="get",
    )

    cache.put("Plain Song", "Artist", 200, plain)
    cache.put("Instrumental", "Composer", 100, instrumental)

    assert cache.get("Plain Song", "Artist", 200) == plain
    assert cache.get("Instrumental", "Composer", 100) == instrumental


def test_cache_key_normalizes_case_whitespace_and_rounds_duration() -> None:
    assert cache_key(" 505 ", "ARCTIC   Monkeys", 253.2) == cache_key(
        "505", "arctic monkeys", 253.4
    )
    assert cache_key("505", "Arctic Monkeys", 253.2) != cache_key(
        "505", "Arctic Monkeys", 254.4
    )
    assert cache_key("505", "Arctic Monkeys", 253) != cache_key(
        "505", "Arctic Monkeys", None
    )
    assert cache_key("505", "Arctic Monkeys", 253) != cache_key(
        "506", "Arctic Monkeys", 253
    )
    assert cache_key("505", "Arctic Monkeys", 253) != cache_key(
        "505", "Other Artist", 253
    )


def test_duration_outside_api_range_is_treated_as_unknown_in_key() -> None:
    assert cache_key("Long Mix", "DJ", 9000) == cache_key("Long Mix", "DJ", None)
    assert cache_key("Long Mix", "DJ", 0.2) == cache_key("Long Mix", "DJ", None)


def test_corrupt_json_is_a_miss(tmp_path) -> None:
    cache = LyricsCache(tmp_path)
    cache.put("505", "Arctic Monkeys", 253, make_record())
    entry = next(cache.directory.glob("*.json"))
    entry.write_text("{not valid json", encoding="utf-8")

    assert cache.get("505", "Arctic Monkeys", 253) is None


def test_wrong_schema_version_is_a_miss(tmp_path) -> None:
    cache = LyricsCache(tmp_path)
    cache.put("505", "Arctic Monkeys", 253, make_record())
    entry = next(cache.directory.glob("*.json"))
    payload = json.loads(entry.read_text(encoding="utf-8"))
    payload["version"] = 999
    entry.write_text(json.dumps(payload), encoding="utf-8")

    assert cache.get("505", "Arctic Monkeys", 253) is None


def test_invalid_record_in_cache_is_a_miss(tmp_path) -> None:
    cache = LyricsCache(tmp_path)
    cache.put("505", "Arctic Monkeys", 253, make_record())
    entry = next(cache.directory.glob("*.json"))
    payload = json.loads(entry.read_text(encoding="utf-8"))
    payload["record"]["duration"] = "not a number"
    entry.write_text(json.dumps(payload), encoding="utf-8")

    assert cache.get("505", "Arctic Monkeys", 253) is None


def test_write_failure_returns_false_and_get_is_a_miss(tmp_path) -> None:
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("file", encoding="utf-8")
    cache = LyricsCache(blocker)

    assert cache.put("505", "Arctic Monkeys", 253, make_record()) is False
    assert cache.get("505", "Arctic Monkeys", 253) is None


def test_no_temporary_files_are_left_behind(tmp_path) -> None:
    cache = LyricsCache(tmp_path)
    cache.put("505", "Arctic Monkeys", 253, make_record())
    names = [path.name for path in cache.directory.iterdir()]
    assert len(names) == 1
    assert names[0].endswith(".json")
    assert not names[0].startswith(".tmp-")


def test_default_cache_root_honours_environment(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("LYRIGLIDE_CACHE_DIR", str(tmp_path / "explicit"))
    assert default_cache_root() == tmp_path / "explicit"

    monkeypatch.delenv("LYRIGLIDE_CACHE_DIR")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert default_cache_root() == tmp_path / "xdg" / "lyriglide"
