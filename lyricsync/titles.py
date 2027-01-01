"""Turn messy media-player metadata into a clean track title and artist.

Browser media sessions (especially YouTube) often report titles such as
``"Artist - Song (Official Video) [Lyrics] [HD]"`` and channel names such as
``"Artist - Topic"``.  LRCLIB needs the plain song title and artist, so this
module removes presentation noise conservatively while preserving meaningful
version tags such as ``(Live)``, ``(Acoustic)`` or ``(Remix)``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

__all__ = ["CleanTitle", "clean_artist", "clean_track"]


@dataclass(frozen=True, slots=True)
class CleanTitle:
    """A cleaned title/artist pair ready to be sent to a lyrics lookup."""

    title: str
    artist: str


# Values MPRIS sometimes exposes instead of a real artist name.
_GENERIC_ARTISTS = frozenset(
    {
        "",
        "topic",
        "unknown",
        "unknown artist",
        "various artists",
        "va",
        "youtube",
        "youtube music",
    }
)

# Parenthesised/bracketed labels that carry no information about the lyrics.
# A tag is removed when every word in it is in this set (e.g. "Official Music
# Video HD", "Lyrics", "Visualizer", "Audio Only", "M/V") or when it is a
# remaster tag.  "Live", "Acoustic", "Remix", "feat.", etc. are intentionally
# absent so version-specific lyrics are not confused with the studio version.
_NOISE_WORDS = frozenset(
    """
    official music video videos lyric lyrics audio visualizer visualiser
    hd hq uhd 4k 8k 1080p 720p 480p 2160p explicit clean full high quality
    ultra only with on screen version stereo dolby atmos
    """.split()
)

# Kept separately so a lone "V" (for example the "V" in "Parts I-V") is never
# mistaken for a video tag.
_NOISE_ALIASES = frozenset({"mv", "m v"})

_REMASTER_RE = re.compile(
    r"(?:digitally )?(?:(?:\d{4}) )?remaster(?:ed)?(?: \d{4})?(?: version)?"
)

# Words that start a version suffix such as "- Live" or "- Remix".  Without an
# artist name, "Song - Live" must not be mistaken for "Artist - Song".
_VERSION_TAIL_WORDS = frozenset(
    {
        "acoustic",
        "bootleg",
        "cover",
        "demo",
        "edit",
        "extended",
        "feat",
        "featuring",
        "from",
        "ft",
        "instrumental",
        "karaoke",
        "live",
        "mix",
        "mono",
        "nightcore",
        "orchestral",
        "piano",
        "radio",
        "remaster",
        "remastered",
        "remix",
        "remixed",
        "reverb",
        "session",
        "sessions",
        "slowed",
        "sped",
        "stereo",
        "unplugged",
        "version",
    }
)

# Channel-name endings that suggest the artist field is a YouTube channel
# rather than the performer.  Only used to decide whether "Artist - Song" in
# the title should be split when an artist value is already present.
_CHANNEL_SUFFIXES = (
    "vevo",
    "topic",
    "official",
    "records",
    "recordings",
    "music",
    "tv",
    "films",
    "entertainment",
    "media",
    "label",
    "channel",
)

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200d\u2060\ufeff]")
_WHITESPACE_RE = re.compile(r"\s+")
_TOPIC_SUFFIX_RE = re.compile(r"\s*[-\u2013\u2014]\s*topic\s*$", re.IGNORECASE)
_BRACKETED_RE = re.compile(r"[\(\[\{]([^\(\)\[\]\{\}]*)[\)\]\}]")
_SPACED_DASH_RE = re.compile(r"\s+[-\u2013\u2014]\s+")
_TRAILING_SEGMENT_RE = re.compile(r"\s*[-\u2013\u2014|]\s*([^-\u2013\u2014|]+?)\s*$")
_EDGE_CHARS = " \t\r\n-\u2013\u2014|"


def _normalize_text(value: str) -> str:
    """Normalize unicode and whitespace without changing the actual words."""

    value = unicodedata.normalize("NFC", value or "")
    value = _ZERO_WIDTH_RE.sub("", value)
    return _WHITESPACE_RE.sub(" ", value).strip()


def _phrase_words(value: str) -> list[str]:
    """Lower-case ASCII-ish words used to classify tag phrases."""

    value = unicodedata.normalize("NFKC", value).casefold()
    return re.findall(r"[a-z0-9]+", value)


def _is_noise_phrase(value: str) -> bool:
    words = _phrase_words(value)
    if not words:
        return False
    normalized = " ".join(words)
    if normalized in _NOISE_ALIASES or _REMASTER_RE.fullmatch(normalized):
        return True
    return all(word in _NOISE_WORDS for word in words)


def _looks_like_version_tail(value: str) -> bool:
    words = _phrase_words(value)
    return bool(words) and words[0] in _VERSION_TAIL_WORDS


def _strip_bracketed_noise(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        return " " if _is_noise_phrase(match.group(1)) else match.group(0)

    return _BRACKETED_RE.sub(replace, value)


def _strip_trailing_noise(value: str) -> str:
    """Remove unbracketed suffixes such as ``" - Official Video"``."""

    while True:
        match = _TRAILING_SEGMENT_RE.search(value)
        if match is None or not _is_noise_phrase(match.group(1)):
            return value

        prefix = value[: match.start()].strip(_EDGE_CHARS)
        if not prefix:
            return value
        value = prefix


def _tidy(value: str) -> str:
    return _normalize_text(value).strip(_EDGE_CHARS)


def _folded_words(value: str) -> list[str]:
    value = unicodedata.normalize("NFKC", value).casefold()
    return re.findall(r"[^\W_]+", value)


def _identity_words(value: str) -> list[str]:
    words = _folded_words(value)
    if len(words) > 1 and words[0] == "the":
        words = words[1:]
    return words


def _has_leading_the(value: str) -> bool:
    words = _folded_words(value)
    return len(words) > 1 and words[0] == "the"


def _artist_identity(value: str) -> str:
    """Comparison key that tolerates case, punctuation and channel suffixes."""

    identity = "".join(_identity_words(value))
    changed = True
    while changed and len(identity) > 6:
        changed = False
        for suffix in ("vevo", "topic", "official"):
            if identity.endswith(suffix) and len(identity) > len(suffix) + 2:
                identity = identity[: -len(suffix)]
                changed = True
                break
    if identity.startswith("official") and len(identity) > 10:
        identity = identity[len("official") :]
    return identity


def _looks_like_channel(value: str) -> bool:
    identity = "".join(_identity_words(value))
    return any(
        identity.endswith(suffix) and len(identity) > len(suffix)
        for suffix in _CHANNEL_SUFFIXES
    )


def _same_artist(left: str, right: str) -> bool:
    left_identity = _artist_identity(left)
    return bool(left_identity) and left_identity == _artist_identity(right)


def clean_artist(artist: str) -> str:
    """Clean a channel/artist value; generic placeholders become ``""``."""

    cleaned = _normalize_text(artist)
    while True:
        stripped = _TOPIC_SUFFIX_RE.sub("", cleaned).strip()
        if stripped == cleaned:
            break
        cleaned = stripped

    cleaned = _tidy(cleaned)
    if cleaned.casefold() in _GENERIC_ARTISTS:
        return ""
    return cleaned


def clean_track(title: str, artist: str = "") -> CleanTitle:
    """Return the likely song title and artist for an MPRIS metadata pair.

    Cleaning is deliberately conservative:

    * ``(Official Video)``, ``[Lyrics]``, ``[HD]`` and similar tags are removed.
    * ``(Live)``, ``(Acoustic)``, ``(Remix)``, ``(feat. ...)`` are preserved.
    * A leading ``Artist - `` is split off when the artist is missing, matches
      the reported artist (ignoring case and channel decorations), or the
      reported artist looks like a channel name.
    * ``- Topic`` and generic values such as ``YouTube Music`` are removed from
      the artist; unknown artists are returned as an empty string.
    """

    raw_title = _normalize_text(title)
    raw_artist = _normalize_text(artist)
    cleaned_artist = clean_artist(raw_artist)

    cleaned_title = _strip_bracketed_noise(raw_title)
    cleaned_title = _strip_trailing_noise(_normalize_text(cleaned_title))
    cleaned_title = _tidy(cleaned_title)

    parts = _SPACED_DASH_RE.split(cleaned_title, maxsplit=1)
    if len(parts) == 2:
        left, right = _tidy(parts[0]), _tidy(parts[1])
        artist_matches = bool(cleaned_artist) and _same_artist(cleaned_artist, left)
        artist_is_channel = bool(cleaned_artist) and _looks_like_channel(cleaned_artist)
        # "Song - Live" is a version suffix, not "Artist - Song", unless the
        # reported artist explicitly matches the left-hand side.
        looks_like_song = not _looks_like_version_tail(right) or artist_matches
        artist_allows_split = not cleaned_artist or artist_matches or artist_is_channel
        if left and right and looks_like_song and artist_allows_split:
            resolved_artist = clean_artist(left)
            # Prefer the title's spelling over a missing/channel-style artist
            # ("ArtistVEVO", "Artist Official") or a differently cased value,
            # but keep a leading "The" that only the reported artist has.
            keep_existing = _has_leading_the(cleaned_artist) and not _has_leading_the(left)
            if resolved_artist and (not cleaned_artist or artist_is_channel or not keep_existing):
                cleaned_artist = resolved_artist
            cleaned_title = _tidy(_strip_trailing_noise(right))

    if not cleaned_title:
        cleaned_title = "Unknown title"

    return CleanTitle(title=cleaned_title, artist=cleaned_artist)
