from __future__ import annotations

import os
import re
import urllib.request
from typing import Any, Dict, Optional

from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3, ID3NoHeaderError, TALB, TDRC, TIT2, TPE1, TRCK


def _download_cover(url: Optional[str]) -> Optional[bytes]:
	if not url:
		return None
	try:
		with urllib.request.urlopen(url, timeout=10) as resp:
			return resp.read()
	except Exception:
		return None


def _infer_mime(url: Optional[str]) -> str:
	if not url:
		return "image/jpeg"
	lowered = url.lower()
	if lowered.endswith(".png"):
		return "image/png"
	return "image/jpeg"


def _extract_year(value: Optional[str]) -> Optional[str]:
	if not value:
		return None
	match = re.search(r"\b(19|20)\d{2}\b", value)
	return match.group(0) if match else None


def tag_file(filepath: str, track: Dict[str, Any]) -> None:
	title = track.get("title") or ""
	artist = track.get("artist") or ""
	album = track.get("album") or ""
	track_number = track.get("track_number")
	year = _extract_year(track.get("year") or track.get("release_date"))
	cover_url = track.get("album_art_url")

	ext = os.path.splitext(filepath)[1].lower()
	cover_data = _download_cover(cover_url)
	cover_mime = _infer_mime(cover_url)

	if ext == ".mp3":
		try:
			tags = ID3(filepath)
		except ID3NoHeaderError:
			tags = ID3()

		tags.setall("TIT2", [TIT2(encoding=3, text=title)])
		tags.setall("TPE1", [TPE1(encoding=3, text=artist)])
		tags.setall("TALB", [TALB(encoding=3, text=album)])
		if track_number is not None:
			tags.setall("TRCK", [TRCK(encoding=3, text=str(track_number))])
		if year:
			tags.setall("TDRC", [TDRC(encoding=3, text=year)])
		if cover_data:
			tags.setall(
				"APIC",
				[APIC(encoding=3, mime=cover_mime, type=3, desc="Cover", data=cover_data)],
			)

		tags.save(filepath)
		return

	if ext == ".flac":
		audio = FLAC(filepath)
		audio["title"] = title
		audio["artist"] = artist
		audio["album"] = album
		if track_number is not None:
			audio["tracknumber"] = str(track_number)
		if year:
			audio["date"] = year
		if cover_data:
			pic = Picture()
			pic.data = cover_data
			pic.type = 3
			pic.mime = cover_mime
			audio.clear_pictures()
			audio.add_picture(pic)
		audio.save()
		return

	raise ValueError(f"Unsupported audio format: {ext}")
