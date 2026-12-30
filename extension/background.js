const MEDIA_PATTERN = /\.(m3u8|mp4|webm)(\?|$)/i;
const IGNORE_PATTERN = /\/init(_\d+)?\.(mp4|webm)(\?|$)/i;

chrome.webRequest.onCompleted.addListener(
  (details) => {
    if (!MEDIA_PATTERN.test(details.url)) return;
    if (IGNORE_PATTERN.test(details.url)) return;

    const referer = details.documentUrl || details.initiator || "";

    chrome.storage.local.get("m3u8List").then((data) => {
      const list = data.m3u8List || [];

      // Avoid duplicates
      if (list.some((x) => x.url === details.url)) return;

      list.push({
        url: details.url,
        tabId: details.tabId,
        referer,
        time: Date.now(),
      });

      // Keep only the most recent 20
      if (list.length > 20) list.shift();

      chrome.storage.local.set({ m3u8List: list });
    });
  },
  { urls: ["<all_urls>"] },
  []
);