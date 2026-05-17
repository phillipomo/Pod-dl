**Pod-DL**

This is a personal project that I created because spot dl was really getting on my nerves and because I want to be able to download songs to my iPod directly without dealing with iTunes.

## Setup

1. Create a Spotify app at https://developer.spotify.com/dashboard and copy the client ID + client secret.
2. Open [config.py](config.py) and set:
	- `SPOTIFY_CLIENT_ID`
	- `SPOTIFY_CLIENT_SECRET`
	- `OUTPUT_DIR` (defaults to current directory)
	- `PREFERRED_FORMAT` (`mp3` or `flac`)
	- `BITRATE` (e.g., `320k`)
	- `USE_PIPED` and `PIPED_INSTANCE` if you want to use Piped instead of YouTube directly

## Usage (terminal)

1. Set your credentials and defaults in [config.py](config.py).
2. Run the CLI with a Spotify URL:

```
python main.py <spotify-url>
```

Optional flags:

- `--output <dir>` override the output directory
- `--verbose` print matcher decisions and scores

## Flow (high level)

- Provide a Spotify URL (track/album/playlist).
- The tool resolves the URL, fetches metadata, builds a search query, scores YouTube results, downloads with `yt-dlp`, then tags the file.

## Matcher + downloader

- [matcher.py](matcher.py) takes a track dict (from `SpotifyClient`) and returns the best YouTube URL.
- It uses `isrc` as a fast-path match when available and falls back to scoring title/artist/duration.
- It respects `USE_PIPED` and `PIPED_INSTANCE` from [config.py](config.py).
- [downloader.py](downloader.py) provides `download(url, output_path)` and applies `PREFERRED_FORMAT` and `BITRATE` when invoking `yt-dlp`.

## Tags

The tagger writes the following fields to the downloaded file:

- `title` — track title
- `artist` — primary artist(s)
- `album` — album name
- `track_number` — track index on the album
- `year` — extracted from `track["year"]` or `track["release_date"]` when available
- `cover_art` — album art embedded from `album_art_url`

## Spotify client

- `spotify.py` exposes a `SpotifyClient` class wrapping `spotipy`.
- Methods:
	- `get_track(url)`
	- `get_album(url)`
	- `get_playlist(url)`
- Each method returns a list of dicts with the fields:
	- `title`
	- `artist`
	- `album`
	- `duration_ms`
	- `track_number`
	- `album_art_url`
	- `isrc`
- The `isrc` field is always included when Spotify provides it and should be used for matching.

enjoy