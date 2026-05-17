from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import yt_dlp
from rapidfuzz import fuzz

from config import PIPED_INSTANCE, USE_PIPED


# Tuneable constants


# Max seconds of duration difference before a candidate is rejected entirely.
DURATION_HARD_LIMIT_S = 15

# Score thresholds — if the best candidate scores below MIN_CONFIDENCE we log
# it as a failure rather than silently downloading the wrong thing.
MIN_CONFIDENCE = 40

# Number of YouTube search candidates to fetch per track.
MAX_CANDIDATES = 5

# Words in a YouTube title that strongly suggest it's NOT a clean studio cut.
_BAD_TITLE_TOKENS = re.compile(
    r"\b(live|cover|covers|remix|karaoke|instrumental|acoustic|tribute|"
    r"mashup|medley|parody|nightcore|sped.?up|slowed|reverb|bootleg|"
    r"fan.?made|extended|edit|version)\b",
    re.IGNORECASE,
)

# Words that indicate an official / high-quality upload.
_GOOD_CHANNEL_TOKENS = re.compile(
    r"(vevo|official|provided to youtube|auto.?generated|topic)",
    re.IGNORECASE,
)


# Data classes

@dataclass
class Candidate:
    """A single YouTube search result with its raw metadata."""
    url: str
    title: str
    channel: str
    duration_s: Optional[float]          # seconds, None if unavailable
    view_count: Optional[int]
    description: str = ""

    # Computed during scoring
    score: float = field(default=0.0, init=False)
    score_breakdown: Dict[str, float] = field(default_factory=dict, init=False)


# Search helpers


def _ydl_opts_flat() -> Dict[str, Any]:
    """yt-dlp options for metadata-only flat extraction (no download)."""
    return {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist",
        "skip_download": True,
        "noplaylist": True,
    }


def _search_youtube(query: str, max_results: int = MAX_CANDIDATES) -> List[Candidate]:
    """Return up to *max_results* Candidate objects for a YouTube search query."""
    search_url = f"ytsearch{max_results}:{query}"
    candidates: List[Candidate] = []

    with yt_dlp.YoutubeDL(_ydl_opts_flat()) as ydl:
        try:
            info = ydl.extract_info(search_url, download=False)
        except Exception:
            return []

    for entry in (info or {}).get("entries", []):
        if not entry:
            continue
        url = entry.get("url") or entry.get("webpage_url") or ""
        if not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={entry.get('id', '')}"

        candidates.append(Candidate(
            url=url,
            title=entry.get("title", ""),
            channel=entry.get("channel", "") or entry.get("uploader", ""),
            duration_s=entry.get("duration"),
            view_count=entry.get("view_count"),
            description=entry.get("description", "") or "",
        ))

    return candidates


def _search_piped(query: str, max_results: int = MAX_CANDIDATES) -> List[Candidate]:
    """Return candidates from a Piped instance (falls back to YouTube on error)."""
    import urllib.request, json

    encoded = quote(query)
    api_url = f"{PIPED_INSTANCE.rstrip('/')}/search?q={encoded}&filter=videos"
    candidates: List[Candidate] = []

    try:
        with urllib.request.urlopen(api_url, timeout=10) as resp:
            data = json.loads(resp.read())
    except Exception:
        # Piped unreachable — fall back gracefully
        return _search_youtube(query, max_results)

    for item in (data.get("items") or [])[:max_results]:
        vid_url = f"https://www.youtube.com/watch?v={item.get('url', '').lstrip('/watch?v=')}"
        # Piped returns duration in seconds as an int
        duration = item.get("duration")
        candidates.append(Candidate(
            url=vid_url,
            title=item.get("title", ""),
            channel=item.get("uploaderName", ""),
            duration_s=float(duration) if duration else None,
            view_count=item.get("views"),
        ))

    return candidates


def _search(query: str) -> List[Candidate]:
    if USE_PIPED:
        return _search_piped(query)
    return _search_youtube(query)


# ISRC fast-path

def _try_isrc(isrc: str) -> Optional[str]:
    """
    Search directly for an ISRC code.  If a result comes back whose title or
    description contains the ISRC, return its URL immediately — no scoring
    needed.  Returns None if nothing convincing is found.
    """
    candidates = _search(f'"{isrc}"')
    for c in candidates:
        haystack = f"{c.title} {c.description}".upper()
        if isrc.upper() in haystack:
            return c.url
    return None

# Scoring

def _duration_score(candidate_s: Optional[float], spotify_ms: Optional[int]) -> float:
    """
    Returns 0-40 points.  Full marks for ≤2 s difference, linearly decays to
    0 at DURATION_HARD_LIMIT_S seconds difference.  Returns 0 if either value
    is missing.
    """
    if candidate_s is None or spotify_ms is None:
        return 0.0
    diff = abs(candidate_s - spotify_ms / 1000)
    if diff > DURATION_HARD_LIMIT_S:
        return 0.0
    # Linear decay: 40 pts at diff=0, 0 pts at diff=DURATION_HARD_LIMIT_S
    return round(40 * (1 - diff / DURATION_HARD_LIMIT_S), 2)


def _title_score(yt_title: str, spotify_title: str, spotify_artist: str) -> float:
    """
    Returns 0-30 points based on fuzzy title similarity.
    Uses token_set_ratio so word order and extra words don't hurt much.
    """
    # Strip common YouTube noise before comparing
    clean_yt = re.sub(
        r"\(?(official (audio|video|music video|lyric video)|"
        r"lyrics?|hd|hq|4k|visualizer|provided to youtube)\)?",
        "",
        yt_title,
        flags=re.IGNORECASE,
    ).strip()

    title_ratio = fuzz.token_set_ratio(spotify_title.lower(), clean_yt.lower())
    artist_ratio = fuzz.partial_ratio(spotify_artist.lower(), clean_yt.lower())

    # Weight title more heavily than artist presence
    combined = title_ratio * 0.7 + artist_ratio * 0.3
    return round(combined * 0.30, 2)   # scale to 0-30


def _channel_score(channel: str, artist: str) -> float:
    """
    Returns 0-20 points.
    - Official / VEVO / Topic channel → 20
    - Channel name fuzzy-matches artist → up to 15
    """
    if _GOOD_CHANNEL_TOKENS.search(channel):
        return 20.0
    artist_ratio = fuzz.partial_ratio(artist.lower(), channel.lower())
    return round(artist_ratio * 0.15, 2)


def _penalty(yt_title: str) -> float:
    """
    Returns a negative score if the title contains red-flag words like
    'live', 'cover', 'karaoke', etc.
    """
    if _BAD_TITLE_TOKENS.search(yt_title):
        return -20.0
    return 0.0


def _view_bonus(view_count: Optional[int]) -> float:
    """
    Tiny bonus (0-5 pts) for view count — helps break ties between otherwise
    equal candidates.  Capped so it never dominates.
    """
    if not view_count:
        return 0.0
    # log10(1M views) ≈ 6, log10(1K views) ≈ 3  → scale to 0-5
    import math
    return round(min(math.log10(max(view_count, 1)) / 6 * 5, 5.0), 2)


def _score_candidate(candidate: Candidate, track: Dict[str, Any]) -> None:
    """Mutate *candidate* in place: fill .score and .score_breakdown."""
    dur   = _duration_score(candidate.duration_s, track.get("duration_ms"))
    title = _title_score(candidate.title, track.get("title", ""), track.get("artist", ""))
    chan  = _channel_score(candidate.channel, track.get("artist", ""))
    pen   = _penalty(candidate.title)
    view  = _view_bonus(candidate.view_count)

    candidate.score_breakdown = {
        "duration": dur,
        "title":    title,
        "channel":  chan,
        "penalty":  pen,
        "views":    view,
    }
    candidate.score = round(dur + title + chan + pen + view, 2)


# Query builders

def _build_queries(track: Dict[str, Any]) -> List[str]:
    """
    Return a prioritised list of search query strings to try.
    We try the most specific first and fall back to broader ones.
    """
    title  = track.get("title", "")
    artist = track.get("artist", "")
    album  = track.get("album", "")

    queries = [
        f"{artist} {title} {album}",                  # specific
        f"{artist} {title} official audio",            # bias toward official uploads
        f"{artist} {title}",                           # broad fallback
    ]
    # Deduplicate while preserving order
    seen: set[str] = set()
    deduped = []
    for q in queries:
        if q not in seen:
            seen.add(q)
            deduped.append(q)
    return deduped


# Public API

def find_best_match(track: Dict[str, Any]) -> Optional[str]:
    """
    Given a track dict (as returned by SpotifyClient), return the YouTube URL
    of the best matching video, or None if no confident match is found.

    Scoring breakdown (max points):
        duration  40 pts  — most important signal
        title     30 pts  — fuzzy title + artist match
        channel   20 pts  — official/VEVO/Topic channel bonus
        penalty  -20 pts  — live/cover/karaoke/remix deduction
        views      5 pts  — mild popularity tiebreaker
    """
    # Fast path: ISRC search
    isrc = track.get("isrc")
    if isrc:
        url = _try_isrc(isrc)
        if url:
            return url

    # Collect and score all candidates across query variants
    all_candidates: List[Candidate] = []
    seen_urls: set[str] = set()

    for query in _build_queries(track):
        for c in _search(query):
            if c.url not in seen_urls:
                seen_urls.add(c.url)
                _score_candidate(c, track)
                # Hard-reject anything where duration difference is too large
                if c.score_breakdown.get("duration", 0) > 0 or track.get("duration_ms") is None:
                    all_candidates.append(c)

    if not all_candidates:
        return None

    best = max(all_candidates, key=lambda c: c.score)

    if best.score < MIN_CONFIDENCE:
        return None   # caller should log this as a failed match

    return best.url


def find_best_match_verbose(track: Dict[str, Any]) -> Dict[str, Any]:
    """
    Same as find_best_match but returns a dict with the URL, score, and full
    breakdown — useful for debugging why a particular track matched badly.

    Returns:
        {
            "url": str | None,
            "score": float,
            "title": str,
            "channel": str,
            "breakdown": { "duration": …, "title": …, … },
            "confident": bool,
        }
    """
    isrc = track.get("isrc")
    if isrc:
        url = _try_isrc(isrc)
        if url:
            return {
                "url": url,
                "score": 100.0,
                "title": "ISRC match",
                "channel": "",
                "breakdown": {"isrc": 100.0},
                "confident": True,
            }

    all_candidates: List[Candidate] = []
    seen_urls: set[str] = set()

    for query in _build_queries(track):
        for c in _search(query):
            if c.url not in seen_urls:
                seen_urls.add(c.url)
                _score_candidate(c, track)
                if c.score_breakdown.get("duration", 0) > 0 or track.get("duration_ms") is None:
                    all_candidates.append(c)

    if not all_candidates:
        return {"url": None, "score": 0.0, "title": "", "channel": "", "breakdown": {}, "confident": False}

    best = max(all_candidates, key=lambda c: c.score)

    return {
        "url": best.url if best.score >= MIN_CONFIDENCE else None,
        "score": best.score,
        "title": best.title,
        "channel": best.channel,
        "breakdown": best.score_breakdown,
        "confident": best.score >= MIN_CONFIDENCE,
    }