const API = "http://127.0.0.1:8000";
const listEl = document.getElementById("list");
const statusEl = document.getElementById("status");
const manualUrl = document.getElementById("manualUrl");
const manualBtn = document.getElementById("manualBtn");
const clearBtn = document.getElementById("clearBtn");

// Cache analysis results so we don't re-query the server every 2s
const analysisCache = new Map();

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

async function renderSingle(item, url) {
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
  btn.onclick = () => downloadStream(url, defaultName, btn);

  div.appendChild(urlSpan);
  div.appendChild(btn);
  listEl.appendChild(div);
}

async function render(items) {
  listEl.innerHTML = "";
  if (!items || items.length === 0) {
    listEl.innerHTML = '<div class="empty">No m3u8 streams detected yet...</div>';
    return;
  }

  // Newest first
  for (const item of [...items].reverse()) {
    let analysis;
    try {
      analysis = await analyzeUrl(item.url);
    } catch (e) {
      await renderSingle(item, item.url);
      continue;
    }

    if (analysis.is_master && analysis.variants && analysis.variants.length > 0) {
      // Render each variant with a clean resolution label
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
          downloadStream(variant.full_url, variantFilename(variant, idx), btn);

        div.appendChild(label);
        div.appendChild(btn);
        listEl.appendChild(div);
      }
    } else {
      await renderSingle(item, item.url);
    }
  }
}

async function downloadStream(url, filename, btn) {
  if (btn) {
    btn.textContent = "Downloading…";
    btn.disabled = true;
  }

  statusEl.textContent = "Sending to local server…";

  try {
    const res = await fetch(`${API}/download`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, output: filename }),
    });

    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Download failed");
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

      // Still running — keep polling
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
      // Auto-select the highest-bandwidth variant for manual paste
      const best = analysis.variants.reduce(
        (a, b) => (b.bandwidth || 0) - (a.bandwidth || 0),
        analysis.variants[0]
      );
      const filename = variantFilename(best, 0);
      statusEl.textContent = `Auto-selecting ${resolutionLabel(best)}…`;
      await downloadStream(best.full_url, filename, manualBtn);
    } else {
      const defaultName = (url.split("/").pop() || "lecture.m3u8").replace(
        /\.m3u8$/i,
        ".mp4"
      );
      await downloadStream(url, defaultName, manualBtn);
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
  render([]);
  statusEl.textContent = "Cleared.";
};

// Load detected streams
async function load() {
  const data = await chrome.storage.local.get("m3u8List");
  render(data.m3u8List || []);
}

load();
// Refresh every 2 seconds so newly detected streams appear automatically
setInterval(load, 2000);
