"""
HLS Stream Analyzer + Downloader

Purpose: Inspect an HLS (.m3u8) stream to determine whether it can be
downloaded locally into a single MP4. Supports both single playlists and
master playlists (#EXT-X-STREAM-INF) with multiple quality variants and
separate audio tracks (#EXT-X-MEDIA:TYPE=AUDIO).

Usage:
    python hls_analyzer.py "https://example.com/path/prog_index.m3u8"

Requirements:
    pip install requests
    ffmpeg (optional for single-stream merge, required for muxing separate audio/video)
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests


class HLSStream:
    def __init__(self, playlist_url: str, session: requests.Session | None = None):
        self.playlist_url = playlist_url
        self.session = session or requests.Session()
        self.base_url = self._base_url(playlist_url)
        self.text: str = ""
        self.segments: list[str] = []
        self.init_segment: str | None = None
        self.encrypted: bool = False
        self.target_duration: int | None = None
        self.total_duration: float = 0.0
        self.is_master: bool = False
        self.variants: list[dict] = []
        self.audio_tracks: list[dict] = []

    @staticmethod
    def _base_url(playlist_url: str) -> str:
        """Return the directory URL containing the playlist."""
        parsed = urlparse(playlist_url)
        path_parts = parsed.path.rsplit("/", 1)
        directory = path_parts[0] if len(path_parts) > 1 else ""
        return f"{parsed.scheme}://{parsed.netloc}{directory}/"

    @staticmethod
    def _parse_attributes(line: str) -> dict[str, str]:
        """Parse HLS attribute-list tags (#EXT-X-STREAM-INF, #EXT-X-MEDIA) into a dict."""
        attrs: dict[str, str] = {}
        content = line.split(":", 1)[1] if ":" in line else ""
        pattern = re.compile(r'([A-Z-]+)=(?:"([^"]*)"|([^,]+))')
        for match in pattern.finditer(content):
            key = match.group(1)
            value = match.group(2) if match.group(2) is not None else match.group(3)
            attrs[key] = value
        return attrs

    def estimate_disk_space(self) -> int:
        """Return estimated bytes needed (head request on first segment or variant)."""
        if not self.segments and not self.variants:
            return 0

        test_url = None
        if self.segments:
            test_url = self.segment_url(self.segments[0])
        elif self.variants:
            test_url = self.variants[0]["full_url"]

        if not test_url:
            return 0

        try:
            resp = self.session.head(test_url, timeout=15)
            size = int(resp.headers.get("Content-Length", 0) or 0)
        except Exception:
            size = 450_000  # conservative fallback

        count = len(self.segments) if self.segments else 1
        return size * count + (450_000 if self.init_segment else 0)

    def fetch_playlist(self) -> str:
        resp = self.session.get(self.playlist_url, timeout=30)
        resp.raise_for_status()
        self.text = resp.text
        return self.text

    def parse(self) -> None:
        if not self.text:
            self.fetch_playlist()

        lines = self.text.splitlines()
        i = 0
        while i < len(lines):
            line = lines[i].strip()

            if line.startswith("#EXT-X-KEY"):
                self.encrypted = True

            if line.startswith("#EXT-X-TARGETDURATION:"):
                self.target_duration = int(line.split(":", 1)[1])

            if line.startswith("#EXT-X-MAP:"):
                match = re.search(r'URI="([^"]+)"', line)
                if match:
                    self.init_segment = match.group(1)

            if line.startswith("#EXT-X-MEDIA:"):
                attrs = self._parse_attributes(line)
                if attrs.get("TYPE") == "AUDIO" and attrs.get("URI"):
                    self.audio_tracks.append({
                        "group_id": attrs.get("GROUP-ID"),
                        "name": attrs.get("NAME"),
                        "language": attrs.get("LANGUAGE"),
                        "default": attrs.get("DEFAULT") == "YES",
                        "uri": attrs["URI"],
                        "full_url": urljoin(self.base_url, attrs["URI"]),
                    })

            if line.startswith("#EXT-X-STREAM-INF"):
                self.is_master = True
                attrs = self._parse_attributes(line)
                # The next line is the variant playlist URI — consume it
                # so it isn't mistakenly treated as a media segment.
                if i + 1 < len(lines):
                    uri = lines[i + 1].strip()
                    i += 1
                    if uri and not uri.startswith("#"):
                        self.variants.append({
                            "resolution": attrs.get("RESOLUTION"),
                            "bandwidth": (
                                int(attrs["BANDWIDTH"]) if attrs.get("BANDWIDTH") else 0
                            ),
                            "codecs": attrs.get("CODECS"),
                            "audio_group": attrs.get("AUDIO"),
                            "uri": uri,
                            "full_url": urljoin(self.base_url, uri),
                        })

            # Only collect media segments for non-master playlists
            if line and not line.startswith("#") and not self.is_master:
                self.segments.append(line)

            i += 1

        # Estimate total duration from EXTINF values
        self.total_duration = 0.0
        for line in self.text.splitlines():
            if line.startswith("#EXTINF:"):
                try:
                    duration = float(line.split(":", 1)[1].split(",")[0])
                    self.total_duration += duration
                except ValueError:
                    pass

    def find_audio_track(self, audio_group: str | None) -> dict | None:
        """Return the matching audio track for a variant's AUDIO group."""
        if not self.audio_tracks:
            return None

        if audio_group:
            matching = [t for t in self.audio_tracks if t["group_id"] == audio_group]
            if matching:
                for t in matching:
                    if t["default"]:
                        return t
                return matching[0]

        for t in self.audio_tracks:
            if t["default"]:
                return t
        return self.audio_tracks[0]

    def report(self) -> None:
        print("=" * 60)
        print("HLS STREAM ANALYSIS")
        print("=" * 60)
        print(f"Playlist URL : {self.playlist_url}")
        print(f"Base URL     : {self.base_url}")
        print(f"Master       : {'YES' if self.is_master else 'NO'}")
        if self.is_master:
            print(f"Variants     : {len(self.variants)}")
            for v in self.variants:
                bw = f"{v['bandwidth'] / 1_000_000:.1f} Mbps" if v["bandwidth"] else "?"
                res = v["resolution"] or "?"
                aud = f" [audio={v['audio_group']}]" if v.get("audio_group") else ""
                print(f"  - {res} @ {bw}{aud} -> {v['uri']}")
            print(f"Audio tracks : {len(self.audio_tracks)}")
            for a in self.audio_tracks:
                lang = a.get("language") or "?"
                name = a.get("name") or "?"
                dflt = " (default)" if a.get("default") else ""
                print(f"  - [{a.get('group_id')}] {name} ({lang}){dflt} -> {a['uri']}")
        print(f"Encrypted    : {'YES (DRM-protected)' if self.encrypted else 'NO'}")
        print(f"Init segment : {self.init_segment or '(none listed)'}")
        print(f"Segments     : {len(self.segments)}")
        print(f"Target dur.  : {self.target_duration}s")
        print(f"Est. total   : {self.total_duration:.1f}s ({self.total_duration / 60:.1f} minutes)")
        print("=" * 60)

        if self.encrypted:
            print("\nRESULT: Stream is encrypted (#EXT-X-KEY present).")
            print("Cannot download/decrypt without the content key.")
            sys.exit(1)

        if self.is_master and not self.variants:
            print("\nRESULT: Master playlist with no parseable variants.")
            sys.exit(1)

        print("\nRESULT: Stream appears unencrypted and downloadable.")

    def segment_url(self, segment: str) -> str:
        return urljoin(self.base_url, segment)

    def download_segments(self, out_dir: Path, max_workers: int = 8) -> list[Path]:
        out_dir.mkdir(parents=True, exist_ok=True)

        # Disk-space sanity check before we start
        estimated = self.estimate_disk_space()
        free = shutil.disk_usage(out_dir).free
        if free < estimated:
            print(
                f"WARNING: estimated download ~{estimated / 1_048_576:.0f} MB, "
                f"but only {free / 1_048_576:.0f} MB free on {out_dir}"
            )

        downloaded: list[Path] = []

        def fetch_one(index_and_url: tuple[int, str]) -> Path:
            index, url = index_and_url
            dest = out_dir / f"seg_{index:05d}.m4s"
            for attempt in range(3):
                try:
                    self._download_file(url, dest)
                    return dest
                except Exception as exc:
                    if attempt == 2:
                        raise RuntimeError(
                            f"failed after 3 retries: {url}: {exc}"
                        ) from exc

        # Build the ordered job list: init segment first, then segments 0..N
        jobs: list[tuple[int, str]] = []
        if self.init_segment:
            jobs.append((-1, self.segment_url(self.init_segment)))
        for i, seg in enumerate(self.segments):
            jobs.append((i, self.segment_url(seg)))

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(fetch_one, job) for job in jobs]
            for future in as_completed(futures):
                downloaded.append(future.result())

        # Sort so init segment (index -1) comes first, then 0, 1, 2...
        downloaded.sort(
            key=lambda p: int(p.stem.split("_")[1]) if "_" in p.stem else -1
        )
        print(f"Downloaded {len(downloaded)} files to {out_dir}")
        return downloaded

    def _download_file(self, url: str, dest: Path) -> None:
        with self.session.get(url, stream=True, timeout=30) as r:
            r.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in r.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)

    def merge(self, files: list[Path], output: Path) -> None:
        """Merge downloaded fMP4 (.m4s) segments into a single MP4.

        Binary-concatenates init + media segments in order (required for fMP4),
        then remuxes with ffmpeg -c copy for a clean, seekable MP4 container.
        Streams in 1 MB chunks so RAM usage stays low.
        """
        output.parent.mkdir(parents=True, exist_ok=True)

        # 1. Stream-concatenate init + all .m4s segments in order
        raw_path = output.with_suffix(".raw.mp4")
        with open(raw_path, "wb") as out:
            for path in files:
                with open(path, "rb") as inp:
                    while True:
                        chunk = inp.read(1024 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)

        # 2. Check if ffmpeg is available to remux cleanly
        try:
            ffmpeg_available = (
                subprocess.run(
                    ["ffmpeg", "-version"],
                    capture_output=True,
                ).returncode
                == 0
            )
        except FileNotFoundError:
            ffmpeg_available = False

        if ffmpeg_available:
            cmd = [
                "ffmpeg", "-y",
                "-i", str(raw_path),
                "-c", "copy",
                str(output),
            ]
            subprocess.run(cmd, check=True)
            raw_path.unlink(missing_ok=True)
            print(f"Merged via binary concat + ffmpeg remux -> {output}")
        else:
            raw_path.replace(output)
            print(f"Merged via streaming concat (no ffmpeg) -> {output}")

    @staticmethod
    def mux_video_and_audio(video_path: Path, audio_path: Path, output_path: Path) -> None:
        """Mux separate video and audio MP4 files into a single final MP4."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-i", str(audio_path),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c", "copy",
            str(output_path),
        ]
        subprocess.run(cmd, check=True)
        print(f"Muxed video + audio via ffmpeg -> {output_path}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Analyze and download an unencrypted HLS stream to MP4"
    )
    parser.add_argument("playlist_url", help="URL of the .m3u8 playlist")
    parser.add_argument(
        "--output", default="lecture.mp4",
        help="Output MP4 filename (default: lecture.mp4)",
    )
    parser.add_argument(
        "--tmp-dir", default="hls_download",
        help="Temporary directory for segments (default: hls_download)",
    )
    parser.add_argument(
        "--analyze-only", action="store_true",
        help="Only analyze the playlist, do not download",
    )
    args = parser.parse_args()

    stream = HLSStream(args.playlist_url)
    stream.parse()
    stream.report()

    if args.analyze_only:
        return

    if stream.encrypted:
        print("Aborting download: stream is encrypted.")
        sys.exit(1)

    if stream.is_master:
        print("Master playlist detected. Please specify a variant to download.")
        print("Variants:")
        for i, v in enumerate(stream.variants):
            bw = f"{v['bandwidth'] / 1_000_000:.1f} Mbps" if v["bandwidth"] else "?"
            print(f"  [{i}] {v['resolution'] or '?'} @ {bw} -> {v['uri']}")
        sys.exit(1)

    tmp_dir = Path(args.tmp_dir)
    files = stream.download_segments(tmp_dir)
    stream.merge(files, Path(args.output))

    print(f"\nDone. Output: {args.output}")


if __name__ == "__main__":
    main()