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
    variant_index: int | None = None


# In-memory job store (fine for a lean portfolio project)
jobs: dict[str, dict] = {}


def _run_download(
    job_id: str, url: str, output: str, variant_index: int | None
):
    """Background thread: analyze, download, merge."""
    output_path = DOWNLOAD_DIR / output
    tmp_dir = DOWNLOAD_DIR / f"tmp_{job_id}"

    try:
        jobs[job_id]["status"] = JobStatus.RUNNING

        session = requests.Session()
        stream = HLSStream(url, session=session)
        stream.parse()

        if stream.encrypted:
            jobs[job_id]["status"] = JobStatus.FAILED
            jobs[job_id]["error"] = "Stream is encrypted (#EXT-X-KEY present)"
            return

        # Resolve master playlist variant
        target_url = url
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
            target_url = stream.variants[variant_index]["full_url"]
            # Re-parse the selected variant playlist to get its segments
            variant_stream = HLSStream(target_url, session=session)
            variant_stream.parse()
            stream = variant_stream

        files = stream.download_segments(tmp_dir)
        stream.merge(files, output_path)

        jobs[job_id]["status"] = JobStatus.DONE
        jobs[job_id]["result"] = {
            "file": output,
            "path": str(output_path),
            "size_bytes": output_path.stat().st_size if output_path.exists() else 0,
        }
    except Exception as exc:
        jobs[job_id]["status"] = JobStatus.FAILED
        jobs[job_id]["error"] = str(exc)
    finally:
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
        "variant_index": req.variant_index,
        "result": None,
        "error": None,
    }

    thread = threading.Thread(
        target=_run_download,
        args=(job_id, req.url, req.output, req.variant_index),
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
