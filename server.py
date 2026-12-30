"""
FastAPI wrapper around hls_analyzer.py
Run:  uvicorn server:app --reload   (or: python server.py)
"""

import shutil
import threading
import uuid
from enum import Enum
from pathlib import Path

import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from hls_analyzer import HLSStream

app = FastAPI(title="HLS Analyzer API", version="1.0.0")

# Allow the browser extension (chrome-extension://*) to call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DOWNLOAD_DIR = Path("downloads")
DOWNLOAD_DIR.mkdir(exist_ok=True)


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class AnalyzeRequest(BaseModel):
    url: str


class DownloadRequest(BaseModel):
    url: str
    output: str = "lecture.mp4"
    output_dir: str | None = None
    variant_index: int | None = None


# In-memory job store (fine for a lean portfolio project)
jobs: dict[str, dict] = {}


def get_unique_output_path(filename: str, output_dir: str | None = None) -> Path:
    """
    Resolves the target folder (creating it if needed) and returns a unique
    file path using sequential numbering if a file with the same name exists.
    Example: lecture.mp4 -> lecture_1.mp4 -> lecture_2.mp4
    """
    base_dir = Path(output_dir).expanduser().resolve() if output_dir else DOWNLOAD_DIR
    base_dir.mkdir(parents=True, exist_ok=True)

    target = base_dir / filename
    if not target.exists():
        return target

    stem, suffix = target.stem, target.suffix
    counter = 1
    while (candidate := base_dir / f"{stem}_{counter}{suffix}").exists():
        counter += 1
    return candidate


def _run_download(
    job_id: str,
    url: str,
    output: str,
    output_dir: str | None,
    variant_index: int | None,
):
    """Background thread: analyze, download video (+ separate audio if present), merge."""
    output_path = get_unique_output_path(output, output_dir)
    # Keep temp segments next to output_path so custom drives save C: space
    tmp_dir = output_path.parent / f"tmp_{job_id}"

    try:
        jobs[job_id]["status"] = JobStatus.RUNNING

        session = requests.Session()
        stream = HLSStream(url, session=session)
        stream.parse()

        if stream.encrypted:
            jobs[job_id]["status"] = JobStatus.FAILED
            jobs[job_id]["error"] = "Stream is encrypted (#EXT-X-KEY present)"
            return

        audio_track = None
        if stream.is_master:
            if variant_index is None:
                jobs[job_id]["status"] = JobStatus.FAILED
                jobs[job_id]["error"] = {
                    "message": "Master playlist: please select a variant",
                    "variants": stream.variants,
                }
                return
            if variant_index < 0 or variant_index >= len(stream.variants):
                jobs[job_id]["status"] = JobStatus.FAILED
                jobs[job_id]["error"] = "Invalid variant index"
                return

            selected = stream.variants[variant_index]
            audio_track = stream.find_audio_track(selected.get("audio_group"))

            variant_stream = HLSStream(selected["full_url"], session=session)
            variant_stream.parse()
            stream = variant_stream

        # Download video segments
        video_files = stream.download_segments(tmp_dir / "video")

        if audio_track:
            # Separate audio stream detected: merge both into temp MP4s, then mux
            video_mp4 = tmp_dir / "video_only.mp4"
            audio_mp4 = tmp_dir / "audio_only.mp4"
            stream.merge(video_files, video_mp4)

            audio_stream = HLSStream(audio_track["full_url"], session=session)
            audio_stream.parse()
            audio_files = audio_stream.download_segments(tmp_dir / "audio")
            audio_stream.merge(audio_files, audio_mp4)

            HLSStream.mux_video_and_audio(video_mp4, audio_mp4, output_path)
        else:
            stream.merge(video_files, output_path)

        jobs[job_id]["status"] = JobStatus.DONE
        jobs[job_id]["result"] = {
            "file": output_path.name,
            "path": str(output_path),
            "had_separate_audio": audio_track is not None,
            "size_bytes": output_path.stat().st_size if output_path.exists() else 0,
        }
    except Exception as exc:
        jobs[job_id]["status"] = JobStatus.FAILED
        jobs[job_id]["error"] = str(exc)
        print(f"[Job {job_id}] FAILED: {exc} (keeping temp folder: {tmp_dir})")
    finally:
        # Only clean up temp segments when the job succeeds
        if jobs[job_id]["status"] == JobStatus.DONE:
            shutil.rmtree(tmp_dir, ignore_errors=True)


@app.post("/analyze")
def analyze(req: AnalyzeRequest):
    """Inspect the playlist without downloading."""
    session = requests.Session()
    stream = HLSStream(req.url, session=session)
    try:
        stream.parse()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "url": req.url,
        "is_master": stream.is_master,
        "encrypted": stream.encrypted,
        "segments": len(stream.segments),
        "init_segment": stream.init_segment,
        "target_duration": stream.target_duration,
        "total_duration": stream.total_duration,
        "variants": stream.variants,
        "audio_tracks": stream.audio_tracks,
        "downloadable": not stream.encrypted,
    }


@app.post("/download")
def download(req: DownloadRequest):
    """Kick off a background download job and return the job id."""
    session = requests.Session()
    stream = HLSStream(req.url, session=session)
    try:
        stream.parse()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if stream.encrypted:
        raise HTTPException(status_code=400, detail="Stream is encrypted (#EXT-X-KEY present)")

    if stream.is_master and req.variant_index is None:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Master playlist: please select a variant",
                "variants": stream.variants,
            },
        )

    if stream.is_master and (
        req.variant_index is None
        or req.variant_index < 0
        or req.variant_index >= len(stream.variants)
    ):
        raise HTTPException(status_code=400, detail="Invalid variant index")

    job_id = uuid.uuid4().hex
    jobs[job_id] = {
        "status": JobStatus.PENDING,
        "url": req.url,
        "output": req.output,
        "output_dir": req.output_dir,
        "variant_index": req.variant_index,
        "result": None,
        "error": None,
    }

    thread = threading.Thread(
        target=_run_download,
        args=(job_id, req.url, req.output, req.output_dir, req.variant_index),
        daemon=True,
    )
    thread.start()

    return {"job_id": job_id, "status": JobStatus.PENDING}


@app.get("/status/{job_id}")
def status(job_id: str):
    """Poll job progress from the extension popup."""
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.get("/downloads/{filename}")
def get_file(filename: str):
    """Serve a previously downloaded MP4 (optional convenience endpoint)."""
    path = DOWNLOAD_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path, media_type="video/mp4", filename=filename)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)