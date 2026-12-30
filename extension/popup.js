const API = "http://127.0.0.1:8000";
const listEl = document.getElementById("list");
const statusEl = document.getElementById("status");
const manualUrl = document.getElementById("manualUrl");
const manualBtn = document.getElementById("manualBtn");
const clearBtn = document.getElementById("clearBtn");

// Cache analysis results so we don't re-query the server
const analysisCache = new Map();
let lastRenderedSignature = "";

async function analyzeUrl(url) {
  if (analysisCache.has(url)) return analysisCache.get(url);
  const res = await fetch(`${API}/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url }),
  });
  if (!res.ok) throw new Error("Analyze failed");
  const data = await res.json();
  analysisCache.set(url, data);
  return data;
}

function resolutionLabel(variant) {
  if (variant.resolution) {
    const [, height] = variant.resolution.split("x");
    return height ? `${height}p` : variant.resolution;
  }
  const mbps = (variant.bandwidth / 1_000_000).toFixed(1);
  return `${mbps} Mbps`;
}

function variantFilename(variant, index) {
  const height = variant.resolution ? variant.resolution.split("x")[1] : `v${index}`;
  return `stream_${height}p.mp4`;
}

function renderSingle(url) {
  const defaultName = (url.split("/").pop() || "lecture.m3u8").replace(
    /\.m3u8$/i,
    ".mp4"
  );

  const div = document.createElement("div");
  div.className = "item";

  const urlSpan = document.createElement("div");
  urlSpan.className = "url";
  urlSpan.textContent = url;

  const btn = document.createElement("button");
  btn.textContent = "Download";
  btn.onclick = () => downloadStream(url, defaultName, btn, null);

  div.appendChild(urlSpan);
  div.appendChild(btn);
  listEl.appendChild(div);
}

async function render(items) {
  listEl.innerHTML = "";

  if (!items || items.length === 0) {
    listEl.classList.add("empty");
    listEl.textContent = "No m3u8 streams detected yet…";
    return;
  }

  listEl.classList.remove("empty");

  // Analyze all items first (newest first)
  const ordered = [...items].reverse();
  const analyzed = await Promise.all(
    ordered.map(async (item) => {
      try {
        const analysis = await analyzeUrl(item.url);
        return { item, analysis };
      } catch (e) {
        return { item, analysis: null };
      }
    })
  );

  // Track every variant and audio URL covered by a master.m3u8 so we hide duplicates
  const coveredUrls = new Set();
  for (const { analysis } of analyzed) {
    if (analysis && analysis.is_master) {
      for (const variant of analysis.variants || []) {
        if (variant.full_url) coveredUrls.add(variant.full_url);
      }
      for (const audio of analysis.audio_tracks || []) {
        if (audio.full_url) coveredUrls.add(audio.full_url);
      }
    }
  }

  for (const { item, analysis } of analyzed) {
    if (analysis && analysis.is_master && analysis.variants && analysis.variants.length > 0) {
      // Render each variant, passing the MASTER URL + variant_index to /download
      for (const [idx, variant] of analysis.variants.entries()) {
        const div = document.createElement("div");
        div.className = "item";

        const label = document.createElement("div");
        label.className = "url";
        const bw = variant.bandwidth
          ? ` • ${(variant.bandwidth / 1_000_000).toFixed(1)} Mbps`
          : "";
        label.textContent = `${resolutionLabel(variant)}${bw}`;

        const btn = document.createElement("button");
        btn.textContent = "Download";
        btn.onclick = () =>
          downloadStream(item.url, variantFilename(variant, idx), btn, idx);

        div.appendChild(label);
        div.appendChild(btn);
        listEl.appendChild(div);
      }
    } else if (!coveredUrls.has(item.url)) {
      // Hide raw Vimeo audio-only sub-playlists if we already have a master playlist
      const isSeparateAudio = /[?&]st=audio(&|$)/i.test(item.url);
      const hasMaster = analyzed.some((a) => a.analysis && a.analysis.is_master);
      if (isSeparateAudio && hasMaster) continue;

      renderSingle(item.url);
    }
  }
}

async function downloadStream(url, filename, btn, variantIndex = null) {
  if (btn) {
    btn.textContent = "Downloading…";
    btn.disabled = true;
  }

  statusEl.textContent = "Sending to local server…";

  try {
    const payload = { url, output: filename };
    if (variantIndex !== null) {
      payload.variant_index = variantIndex;
    }

    const res = await fetch(`${API}/download`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!res.ok) {
      const err = await res.json();
      const detail =
        typeof err.detail === "object"
          ? err.detail.message || JSON.stringify(err.detail)
          : err.detail;
      throw new Error(detail || "Download failed");
    }

    const data = await res.json();
    const jobId = data.job_id;

    // Poll /status until done or failed
    while (true) {
      await new Promise((r) => setTimeout(r, 2000));
      const st = await fetch(`${API}/status/${jobId}`);
      const job = await st.json();

      if (job.status === "done") {
        const mb = (job.result.size_bytes / 1_048_576).toFixed(1);
        statusEl.textContent = `Saved: ${job.result.file} (${mb} MB)`;
        if (btn) {
          btn.textContent = "Done";
        }
        break;
      }

      if (job.status === "failed") {
        const errMsg =
          typeof job.error === "object"
            ? job.error.message || JSON.stringify(job.error)
            : job.error;
        throw new Error(errMsg || "Job failed");
      }
    }
  } catch (e) {
    statusEl.textContent = "Error: " + e.message;
    if (btn) {
      btn.textContent = "Download";
      btn.disabled = false;
    }
  }
}

// Manual URL input
manualBtn.onclick = async () => {
  const url = manualUrl.value.trim();
  if (!url) {
    statusEl.textContent = "Please paste a URL";
    return;
  }

  manualBtn.textContent = "Downloading…";
  manualBtn.disabled = true;

  try {
    const analysis = await analyzeUrl(url);

    if (analysis.is_master && analysis.variants && analysis.variants.length > 0) {
      let bestIdx = 0;
      for (let i = 1; i < analysis.variants.length; i++) {
        if ((analysis.variants[i].bandwidth || 0) > (analysis.variants[bestIdx].bandwidth || 0)) {
          bestIdx = i;
        }
      }
      const best = analysis.variants[bestIdx];
      const filename = variantFilename(best, bestIdx);
      statusEl.textContent = `Auto-selecting ${resolutionLabel(best)}…`;
      await downloadStream(url, filename, manualBtn, bestIdx);
    } else {
      const defaultName = (url.split("/").pop() || "lecture.m3u8").replace(
        /\.m3u8$/i,
        ".mp4"
      );
      await downloadStream(url, defaultName, manualBtn, null);
    }
  } catch (e) {
    statusEl.textContent = "Error: " + e.message;
  } finally {
    manualBtn.textContent = "Download";
    manualBtn.disabled = false;
  }
};

// Clear button
clearBtn.onclick = async () => {
  await chrome.storage.local.remove("m3u8List");
  analysisCache.clear();
  lastRenderedSignature = "";
  render([]);
  statusEl.textContent = "Cleared.";
};

// Load detected streams (only re-render when the URL list actually changes)
async function load() {
  const data = await chrome.storage.local.get("m3u8List");
  const items = data.m3u8List || [];
  const signature = items.map((x) => x.url).join("|");
  if (signature === lastRenderedSignature) return;
  lastRenderedSignature = signature;
  render(items);
}

load();
setInterval(load, 2000);