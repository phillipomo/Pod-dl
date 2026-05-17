from __future__ import annotations

import argparse
import os
import re
import sys
from typing import List

from tqdm import tqdm

from config import OUTPUT_DIR
from downloader import download
from matcher import find_best_match, find_best_match_verbose
from spotify import SpotifyClient
from tagger import tag_file


_SPOTIFY_KIND_RE = re.compile(
	r"(?:open\.spotify\.com/(track|album|playlist)/|spotify:(track|album|playlist):)",
	re.IGNORECASE,
)


def _detect_kind(url: str) -> str:
	match = _SPOTIFY_KIND_RE.search(url)
	if not match:
		raise ValueError("Unsupported Spotify URL format")
	return (match.group(1) or match.group(2) or "").lower()


def _fetch_tracks(client: SpotifyClient, kind: str, url: str) -> List[dict]:
	if kind == "track":
		return client.get_track(url)
	if kind == "album":
		return client.get_album(url)
	if kind == "playlist":
		return client.get_playlist(url)
	raise ValueError(f"Unsupported Spotify URL type: {kind}")


def main() -> int:
	parser = argparse.ArgumentParser(description="Download Spotify tracks via YouTube.")
	parser.add_argument("url", help="Spotify track/album/playlist URL")
	parser.add_argument(
		"--output",
		default=OUTPUT_DIR,
		help="Output directory (defaults to config OUTPUT_DIR)",
	)
	parser.add_argument(
		"--verbose",
		action="store_true",
		help="Print matcher decisions and scores",
	)
	args = parser.parse_args()

	try:
		kind = _detect_kind(args.url)
	except ValueError as exc:
		print(f"Error: {exc}", file=sys.stderr)
		return 2

	output_dir = args.output or "."
	if output_dir:
		os.makedirs(output_dir, exist_ok=True)

	client = SpotifyClient()
	tracks = _fetch_tracks(client, kind, args.url)

	for track in tqdm(tracks, desc="Downloading", unit="track"):
		if args.verbose:
			match_info = find_best_match_verbose(track)
			match_url = match_info.get("url")
			print(
				f"Match: {match_info.get('title', '')} | "
				f"Score: {match_info.get('score', 0)} | "
				f"Confident: {match_info.get('confident', False)}",
			)
		else:
			match_url = find_best_match(track)
		if not match_url:
			title = track.get("title") or "<unknown>"
			artist = track.get("artist") or "<unknown>"
			print(f"No confident match: {artist} - {title}", file=sys.stderr)
			continue

		filepath = download(match_url, output_dir)
		tag_file(filepath, track)

	return 0


if __name__ == "__main__":
	raise SystemExit(main())
