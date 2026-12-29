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

```
---
## Prerequisites
- Python 3.10+ .
- Chrome or Edge (for the browser extension).
- ffmpeg (optional, recommended) — produces a clean MP4 container; falls back to streaming binary concatenation if not installed.


---
## Installation & Setup
1. Clone the repository
  - git clone [https://github.com/avinash-02/hls-streamlens.git](https://github.com/avinash-02/hls-streamlens.git)
  - cd hls-streamlens
2. Install Python dependencies
  - python -m pip install fastapi uvicorn requests

---
## How to Use
**Option A: Browser Extension (One-Click Workflow)**
  1. Start the local server (keep this terminal open):
    - python server.py.
    The API runs at http://127.0.0.1:8000 (interactive docs at http://127.0.0.1:8000/docs).
    
  2. Load the extension:
  - Enable Developer mode (top-right toggle).
  - Click Load unpacked and select the extension/ folder.

  3. Load the extension:
  - Open a page with an HLS video and hit Play.
  - Click the H icon in your browser toolbar to see detected .m3u8 URLs.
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
