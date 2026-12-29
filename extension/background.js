chrome.webRequest.onCompleted.addListener(
  (details) => {
    if (!details.url.includes(".m3u8")) return;

    chrome.storage.local.get("m3u8List").then((data) => {
      const list = data.m3u8List || [];

      // Avoid duplicates
      if (list.some((x) => x.url === details.url)) return;

      list.push({ url: details.url, tabId: details.tabId, time: Date.now() });

      // Keep only the most recent 20
      if (list.length > 20) list.shift();

      chrome.storage.local.set({ m3u8List: list });
    });
  },
  { urls: ["<all_urls>"] },
  []
);
