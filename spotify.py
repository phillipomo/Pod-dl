from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

import spotipy
from spotipy.oauth2 import SpotifyClientCredentials

from config import SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET


class SpotifyClient:
	def __init__(self) -> None:
		auth_manager = SpotifyClientCredentials(
			client_id=SPOTIFY_CLIENT_ID,
			client_secret=SPOTIFY_CLIENT_SECRET,
		)
		self._client = spotipy.Spotify(auth_manager=auth_manager)

	def get_track(self, url: str) -> List[Dict[str, Any]]:
		track = self._client.track(url)
		return [self._track_to_dict(track)]

	def get_album(self, url: str) -> List[Dict[str, Any]]:
		items = self._get_all_items(self._client.album_tracks, url)
		return [self._track_to_dict(item) for item in items]

	def get_playlist(self, url: str) -> List[Dict[str, Any]]:
		items = self._get_all_items(self._client.playlist_items, url)
		tracks = [item.get("track") for item in items]
		return [self._track_to_dict(track) for track in tracks if track]

	def _get_all_items(self, method: Any, url: str) -> List[Dict[str, Any]]:
		response = method(url)
		items: List[Dict[str, Any]] = list(response.get("items", []))
		while response.get("next"):
			response = self._client.next(response)
			items.extend(response.get("items", []))
		return items

	def _track_to_dict(self, track: Dict[str, Any]) -> Dict[str, Any]:
		album = track.get("album", {})
		images = album.get("images", []) if isinstance(album, dict) else []
		album_art_url = images[0]["url"] if images else None
		artists = track.get("artists", [])
		artist_names = ", ".join([artist.get("name", "") for artist in artists]).strip()

		return {
			"title": track.get("name"),
			"artist": artist_names,
			"album": album.get("name"),
			"duration_ms": track.get("duration_ms"),
			"track_number": track.get("track_number"),
			"album_art_url": album_art_url,
			"isrc": (track.get("external_ids") or {}).get("isrc"),
		}
