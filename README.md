# LectureLens Stream Downloader

A lightweight, transparent **HLS (`.m3u8`) and direct progressive video (`.mp4` / `.webm`) analyzer and downloader** combining a Python/FastAPI backend with a Manifest V3 browser extension for Chrome and Edge.

Instead of acting like a black-box download manager, LectureLens lets you inspect what a stream actually is—resolution variants, encryption status, init segment, segment count, and duration—before downloading and stitching it into a single `.mp4`.

---

## Why I Built This

Most general-purpose download managers hide the mechanics of how modern web video actually works behind a single "Download" button. I built **LectureLens Stream Downloader** to:

- **Understand adaptive and direct streaming under the hood** by parsing `.m3u8` playlists, handling fragmented MP4 (`.m4s`) segments, and forwarding authenticated headers for direct video URLs.
- **Keep the workflow lean and transparent**—no bloat, no schedulers, no opaque binaries. Just Python, FastAPI, optional `ffmpeg`, and a minimal Manifest V3 extension.
- **Mirror the convenience of auto-detection tools** (like XDM) while keeping the codebase small enough to read, modify, and learn from in a few minutes.

---

## How It Works (The Basics)

Modern learning platforms typically serve video in one of two ways:

### 1. Adaptive Streaming — HLS (`.m3u8`)
1. **Master Playlist (`master.m3u8`)** — An index listing available quality variants (e.g., 480p, 720p, 1200p) and separate audio tracks.
2. **Media Playlist (`prog_index.m3u8`)** — The table of contents for a single quality level, listing every video chunk along with metadata like duration (`#EXTINF`), initialization segment (`#EXT-X-MAP`), and encryption (`#EXT-X-KEY`).
3. **Media Segments (`.m4s` / `.ts`)** — Hundreds of small chunks (typically ~4–6 seconds each) served over HTTP.

**What LectureLens does:**
It fetches the playlist, parses quality variants and separate audio tracks, verifies the stream is unencrypted (no `#EXT-X-KEY`), downloads the segments concurrently, and merges/muxes them into a single local `.mp4` using `ffmpeg` (or streaming binary concatenation if `ffmpeg` is not installed).

### 2. Direct Progressive Video (`.mp4` / `.webm`)
Platforms like Zoom Cloud Recordings serve a single signed `.mp4` URL directly, often protected by `Referer` and session cookie checks.

**What LectureLens does:**
The extension automatically collects cookies from both the video URL and the referring page and forwards them along with the `Referer` and a browser-like `User-Agent` to the local FastAPI backend, which streams the file straight to disk in 1 MB chunks.

---

## Features

- **Auto-Detection (Browser Extension):** Manifest V3 service worker watches network requests and captures both `.m3u8` and direct `.mp4`/`.webm` URLs automatically while ignoring tiny HLS initialization chunks (like `init_0.mp4`).
- **Master Playlist & Quality Selection:** Parses `#EXT-X-STREAM-INF` to display clean resolution and bitrate options (e.g., `720p • 0.3 Mbps`) and hides duplicate sub-playlist URLs.
- **Authenticated Direct Downloads:** Automatically merges and forwards browser cookies (`chrome.cookies` API), `Referer`, and a Chrome `User-Agent` to bypass `403 Forbidden` checks on signed video URLs.
- **Separate Audio/Video Muxing:** Detects separate audio tracks in HLS master playlists (such as Vimeo streams) and muxes video + audio into a single `.mp4` via `ffmpeg`.
- **Manifest Analysis:** Reports playlist URL, encryption status, init segment, total segment count, target duration, and estimated total runtime.
- **Concurrent Downloads & Background Jobs:** Multi-threaded segment fetching with retries, plus FastAPI background threads and `/status/{job_id}` polling so closing the extension popup doesn't interrupt progress.
- **Unique Filenames:** Automatically appends sequential numbers (`lecture_1.mp4`, `lecture_2.mp4`) to avoid overwriting existing files.
- **Dual Mode:** Use it via the one-click browser extension **or** standalone from the command line.

---

## Project Structure

```text
lecturelens/
├── hls_analyzer.py       # Core HLS parser, analyzer, segment downloader, and FFmpeg merger
├── server.py             # FastAPI local bridge with background jobs & direct stream downloading
├── extension/            # Chrome / Edge Manifest V3 extension
│   ├── manifest.json
│   ├── background.js     # Network listener for .m3u8 / .mp4 / .webm (filters init_*.mp4)
│   ├── popup.html        # Minimal popup UI
│   └── popup.js          # Talks to the local FastAPI server & forwards cookies/referer
├── downloads/            # Created automatically when downloading via the API
└── README.md

```
---
## Prerequisites
- Python 3.10+ .
- Chrome or Edge (for the browser extension).
- ffmpeg (optional, recommended) — produces a clean MP4 container; falls back to streaming binary concatenation if not installed.


---
## Installation & Setup
1. Clone the repository
  - git clone [https://github.com/avinash-02/lecturelens-stream-downloader](https://github.com/avinash-02/lecturelens-stream-downloader)
  - cd hls-streamlens
2. Install Python dependencies
  - python -m pip install fastapi uvicorn requests

---
## How to Use
**Option A: Browser Extension (One-Click Workflow)**
  1. Start the local server (keep this terminal open),the API runs at http://127.0.0.1:8000 (interactive docs at http://127.0.0.1:8000/docs) :
  - python server.py
    
  2. Load the extension:
  - Enable Developer mode (top-right toggle).
  - Click Load unpacked and select the extension/ folder.

  3. Capture & download::
  - Open a page with an HLS/Direct Streaming video and hit Play.
  - Click the L icon in your browser toolbar to see detected .m3u8 URLs.
  - Click Download next to a media playlist (such as v1/prog_index.m3u8 rather than master.m3u8).
  - Your merged .mp4 is saved to the downloads/ folder.
  
**Option B: Command Line (No Extension Needed)**
Analyze a stream without downloading:
- python hls_analyzer.py "[https://example.com/path/prog_index.m3u8](https://example.com/path/prog_index.m3u8)" --analyze-only.

Analyze, download, and merge into an MP4:
- python hls_analyzer.py "[https://example.com/path/prog_index.m3u8](https://example.com/path/prog_index.m3u8)" --output lecture.mp4.

---
## Stopping the Server
Click inside the terminal window running python server.py and press Ctrl + C. 
(Shutting down or restarting your computer also stops it automatically.)

---
## Limitations & Roadmap
- Unencrypted streams only: Streams with #EXT-X-KEY (DRM/AES-encrypted) are detected and intentionally aborted.

- Planned improvements:
- Parse master.m3u8 (#EXT-X-STREAM-INF) to show human-readable resolution labels (1080p, 720p, 480p) in the extension popup instead of raw v0/v1 URLs.
- Add a requirements.txt and one-click launcher (start.bat) or standalone executable for easier non-technical setup.
- Add DASH (.mpd) support.
- Support custom request headers/cookies for authenticated streams.

## Disclaimer
This tool is built for educational purposes and for inspecting or saving unencrypted streams you have permission to download. Respect website terms of service and copyright laws.
