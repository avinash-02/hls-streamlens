# HLS Streamlens

A lightweight, transparent **HLS (`.m3u8`) stream analyzer and downloader** combining a Python/FastAPI backend with a Manifest V3 browser extension for Chrome and Edge.

Instead of acting like a black-box download manager, HLS Streamlens lets you inspect what a stream actually is—encryption status, init segment, segment count, and duration—before downloading and stitching it into a single `.mp4`.

---

## Why I Built This

Most general-purpose download managers hide the mechanics of how modern web video actually works behind a single "Download" button. I built **HLS Streamlens** to:

- **Understand adaptive streaming under the hood** by parsing `.m3u8` playlists and handling fragmented MP4 (`.m4s`) segments directly.
- **Keep the workflow lean and transparent**—no bloat, no schedulers, no opaque binaries. Just Python, FastAPI, optional `ffmpeg`, and a minimal Manifest V3 extension.
- **Mirror the convenience of auto-detection tools** (like XDM) while keeping the codebase small enough to read, modify, and learn from in a few minutes.

---

## How HLS Works (The Basics)

**HLS (HTTP Live Streaming)** is the protocol most modern video platforms use instead of serving one giant `.mp4` file. A video is broken down into:

1. **Master Playlist (`master.m3u8`)** — An index listing available quality variants (e.g., 480p, 720p, 1080p) and where to find them.
2. **Media Playlist (`prog_index.m3u8`)** — The table of contents for a single quality level, listing every video chunk in order along with metadata like duration (`#EXTINF`), initialization segment (`#EXT-X-MAP`), and encryption (`#EXT-X-KEY`).
3. **Media Segments (`.m4s` / `.ts`)** — Hundreds of small chunks (typically ~4–6 seconds each) served over HTTP.

This lets video players start instantly, seek to any timestamp without downloading the whole file, and switch quality dynamically based on your internet speed.

**What HLS Streamlens does:**
It fetches the media playlist, verifies that the stream is unencrypted (no `#EXT-X-KEY`), downloads the init segment and all `.m4s` chunks concurrently, and merges them into a single local `.mp4` using `ffmpeg` (or streaming binary concatenation if `ffmpeg` is not installed).

---

## Features

- **Auto-Detection (Browser Extension):** Manifest V3 service worker watches network requests and captures `.m3u8` URLs automatically as you play a video.
- **Manifest Analysis:** Reports playlist URL, base URL, encryption status, init segment, total segment count, target duration, and estimated total runtime.
- **Concurrent Downloads:** Multi-threaded segment fetching with retries and a disk-space check before downloading.
- **Background Jobs:** FastAPI runs downloads in a background thread with `/status/{job_id}` polling so closing the extension popup doesn't interrupt progress.
- **Dual Mode:** Use it via the one-click browser extension **or** standalone from the command line.

---

## Project Structure

```text
hls-streamlens/
├── hls_analyzer.py       # Core HLS parser, analyzer, segment downloader, and merger
├── server.py             # FastAPI local bridge with background job tracking
├── extension/            # Chrome / Edge Manifest V3 extension
│   ├── manifest.json
│   ├── background.js     # Network listener that captures .m3u8 URLs
│   ├── popup.html        # Minimal popup UI
│   └── popup.js          # Talks to the local FastAPI server
├── downloads/            # Created automatically when downloading via the API
└── README.md

---

## Project Structure
