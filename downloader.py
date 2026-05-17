from __future__ import annotations

import os
from typing import Any, Dict

import yt_dlp

from config import BITRATE, PREFERRED_FORMAT


def _build_opts(output_path: str) -> Dict[str, Any]:
	if output_path and os.path.isdir(output_path):
		outtmpl = os.path.join(output_path, "%(title)s.%(ext)s")
	else:
		base, ext = os.path.splitext(output_path)
		if ext:
			outtmpl = f"{base}.%(ext)s"
		else:
			outtmpl = output_path or "%(title)s.%(ext)s"

	opts: Dict[str, Any] = {
		"format": "bestaudio/best",
		"outtmpl": outtmpl,
		"noplaylist": True,
		"quiet": True,
		"no_warnings": True,
	}

	preferred = PREFERRED_FORMAT.lower()
	if preferred in {"mp3", "flac"}:
		pp: Dict[str, Any] = {
			"key": "FFmpegExtractAudio",
			"preferredcodec": preferred,
		}
		if preferred == "mp3":
			quality = BITRATE.lower().replace("k", "")
			if quality.isdigit():
				pp["preferredquality"] = quality
		opts["postprocessors"] = [pp]

	return opts


def download(url: str, output_path: str) -> str:
	opts = _build_opts(output_path)
	with yt_dlp.YoutubeDL(opts) as ydl:
		info = ydl.extract_info(url, download=True)
		downloads = info.get("requested_downloads") or []
		if downloads:
			filepath = downloads[0].get("filepath")
			if filepath:
				return filepath
		filename = ydl.prepare_filename(info)

	target_ext = PREFERRED_FORMAT.lower()
	if target_ext in {"mp3", "flac"}:
		root, _ = os.path.splitext(filename)
		return f"{root}.{target_ext}"
	return filename
