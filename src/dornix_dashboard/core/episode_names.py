# -*- coding: utf-8 -*-
"""Pull season, episode number and title out of a filename.

Per-episode metadata almost never exists in a home library, but the file
names usually carry everything needed. This handles the naming styles that
actually turn up in the wild and gives up gracefully on the rest.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import re

from dornix_dashboard.core.compat import to_text

# Tags that describe the encode rather than the episode. Stripped from the
# title, since "The Return 1080p x264" is not a title anyone wants to read.
NOISE_WORDS = set(
    [
        "1080p",
        "1080i",
        "720p",
        "480p",
        "2160p",
        "4k",
        "uhd",
        "hd",
        "sd",
        "bluray",
        "blu-ray",
        "brrip",
        "bdrip",
        "dvdrip",
        "dvd",
        "webrip",
        "web-dl",
        "webdl",
        "hdtv",
        "pdtv",
        "x264",
        "x265",
        "h264",
        "h265",
        "hevc",
        "xvid",
        "divx",
        "avc",
        "aac",
        "ac3",
        "dts",
        "dd5",
        "mp3",
        "flac",
        "truehd",
        "atmos",
        "proper",
        "repack",
        "internal",
        "limited",
        "extended",
        "uncut",
        "remastered",
        "multi",
        "dual",
        "subbed",
        "dubbed",
        "hardsub",
        "hdr",
        "sdr",
        "10bit",
        "8bit",
        "yts",
        "yify",
        "rarbg",
        "ettv",
        "eztv",
    ]
)

PATTERNS = [
    # S01E02, s01e02, S1E2
    re.compile(r"[sS](?P<season>\d{1,2})[\s._-]*[eE](?P<episode>\d{1,3})"),
    # 1x02, 01x02
    re.compile(r"(?<!\d)(?P<season>\d{1,2})[xX](?P<episode>\d{1,3})(?!\d)"),
    # Season 1 Episode 2
    re.compile(
        r"season[\s._-]*(?P<season>\d{1,2})[\s._-]*" r"episode[\s._-]*(?P<episode>\d{1,3})",
        re.IGNORECASE,
    ),
    # Episode 2 / Ep 2 / E02, with no season given
    re.compile(r"(?:episode|ep)[\s._-]*(?P<episode>\d{1,3})", re.IGNORECASE),
]

# A bare leading number, e.g. "02 - The Return.mkv". Tried last because it
# happily matches things that are not episode numbers at all.
LEADING_NUMBER = re.compile(r"^(?P<episode>\d{1,3})(?=[\s._-])")

BRACKETS = re.compile(r"[\[\(\{][^\]\)\}]*[\]\)\}]")


LEADING_EPISODE_MARKER = re.compile(r"^[\s._-]*[eE]\d{1,3}(?=[\s._-]|$)")


def _is_noise(token):
    """True for encode tags rather than words belonging to a title."""
    cleaned = token.strip("-\u2013\u2014[](){}").lower()
    if not cleaned:
        return False
    if cleaned in NOISE_WORDS:
        return True
    # Hyphenated tags such as WEB-DL arrive as a single token; treat the
    # whole thing as noise when either half is a known tag.
    if "-" in cleaned:
        parts = [part for part in cleaned.split("-") if part]
        if parts and any(part in NOISE_WORDS for part in parts):
            return True
    if re.match(r"^\d{3,4}[pi]$", cleaned):
        return True
    return bool(re.match("^\\d{1,2}bit$", cleaned))


def _clean_title(text):
    """Turn the leftovers of a filename into something readable.

    Release names put the title first and the technical tags after it, so
    the first tag encountered marks the end of the title. Cutting there
    beats trying to enumerate every tag in existence.
    """
    text = BRACKETS.sub(" ", text)
    text = text.replace("_", " ").replace(".", " ")

    words = []
    for word in text.split():
        if _is_noise(word):
            break
        words.append(word)

    text = " ".join(words)
    text = re.sub(r"\s*-\s*", " - ", text)
    text = text.strip(" -\u2013\u2014\t")
    text = re.sub(r"\s{2,}", " ", text)
    return text


def parse_episode(filename):
    """Return {season, episode, title} for a filename.

    Any field may be None when the name does not carry it.
    """
    result = {"season": None, "episode": None, "title": None}
    if not filename:
        return result

    stem = os.path.splitext(os.path.basename(filename))[0]

    match = None
    for pattern in PATTERNS:
        match = pattern.search(stem)
        if match:
            break

    if match is None:
        match = LEADING_NUMBER.search(stem)

    if match is None:
        title = _clean_title(stem)
        result["title"] = title or None
        return result

    groups = match.groupdict()
    if groups.get("season"):
        try:
            result["season"] = int(groups["season"])
        except (TypeError, ValueError):
            pass
    if groups.get("episode"):
        try:
            result["episode"] = int(groups["episode"])
        except (TypeError, ValueError):
            pass

    # The title follows the episode marker. Nothing there means the file
    # has no episode title: the text before the marker is almost always the
    # series name, and repeating that on every episode is worse than
    # showing nothing.
    tail = stem[match.end() :]
    # Multi-episode files ("S01E01E02") leave a stray marker behind.
    tail = LEADING_EPISODE_MARKER.sub("", tail)
    result["title"] = _clean_title(tail) or None
    return result


# "Season 2", "S02", "Series 2" and the Russian word for season.
SEASON_FOLDER = re.compile(
    "(?:^|[\\s._\\-\\[(])"
    "(?:season|series|saison|staffel|\u0441\u0435\u0437\u043e\u043d|s)"
    "[\\s._\\-]*(\\d{1,2})(?!\\d)",
    re.IGNORECASE | re.UNICODE,
)


def season_from_path(path, series_root):
    """Infer a season number from an intermediate folder name.

    Files are commonly laid out as Series/Season 2/episode.mkv, where the
    number lives in the folder rather than the filename. The series folder
    itself is skipped: "24" or "Friends 1994" is a name, not a season.
    """
    try:
        relative = os.path.relpath(path, series_root)
    except Exception:
        return None

    parts = relative.split(os.sep)[1:-1]
    for part in reversed(parts):
        part = to_text(part)
        match = SEASON_FOLDER.search(part)
        if match:
            try:
                return int(match.group(1))
            except (TypeError, ValueError):
                continue
        if re.match(r"^\d{1,2}$", part.strip()):
            try:
                return int(part.strip())
            except (TypeError, ValueError):
                continue
    return None


def format_episode_label(season, episode):
    """'S01E02', or 'E02' when the season is unknown."""
    # "is not None": season 0 holds the specials and is a real season.
    if season is not None and episode is not None:
        return "S%02dE%02d" % (season, episode)
    if episode is not None:
        return "E%02d" % episode
    return ""
