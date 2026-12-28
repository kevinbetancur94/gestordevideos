const MEDIA_RE = /\.(m3u8|mpd|mp4|webm|mkv)(\?|$)/i;
const SKIP_RE = /(?:^|\/)(?:seg[-_]?\d|chunk[-_]?\d|frag[-_]?\d|init\.mp4|pixel\.|beacon|analytics)/i;
const MAX_PER_TAB = 25;

// tabId -> Map<url, item>
const captured = new Map();

function mediaKind(url) {
  const m = url.match(MEDIA_RE);
  if (!m) return "VIDEO";
  const ext = m[1].toLowerCase();
  if (ext === "m3u8") return "HLS";
  if (ext === "mpd") return "DASH";
  return ext.toUpperCase();
}

function updateBadge(tabId) {
  if (tabId < 0) return;
  const map = captured.get(tabId);
  const count = map ? map.size : 0;
  chrome.action.setBadgeText({ tabId, text: count > 0 ? String(count) : "" }).catch(() => {});
  chrome.action.setBadgeBackgroundColor({ tabId, color: "#E11D48" }).catch(() => {});
}

chrome.webRequest.onBeforeSendHeaders.addListener(
  (details) => {
    if (details.tabId < 0 || details.method === "OPTIONS") return;
    const url = details.url || "";
    if (!url.startsWith("http")) return;
    if (!MEDIA_RE.test(url) || SKIP_RE.test(url)) return;

    const headers = {};
    for (const h of details.requestHeaders || []) {
      const k = (h.name || "").toLowerCase();
      if (k === "referer" || k === "origin" || k === "user-agent" || k === "cookie") {
        headers[k] = h.value || "";
      }
    }

    let map = captured.get(details.tabId);
    if (!map) {
      map = new Map();
      captured.set(details.tabId, map);
    }
    const existing = map.get(url);
    map.set(url, {
      url,
      kind: mediaKind(url),
      referer: headers.referer || details.initiator || (existing && existing.referer) || "",
      origin: headers.origin || (existing && existing.origin) || "",
      userAgent: headers["user-agent"] || (existing && existing.userAgent) || navigator.userAgent,
      cookie: headers.cookie || (existing && existing.cookie) || "",
      isMaster: /master|playlist/i.test(url),
      ts: Date.now(),
    });
    if (map.size > MAX_PER_TAB) {
      const oldest = map.keys().next().value;
      map.delete(oldest);
    }
    updateBadge(details.tabId);
  },
  { urls: ["<all_urls>"] },
  ["requestHeaders", "extraHeaders"]
);

chrome.tabs.onRemoved.addListener((tabId) => {
  captured.delete(tabId);
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.status === "loading" && changeInfo.url) {
    captured.delete(tabId);
    updateBadge(tabId);
  }
});

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type === "GET_MEDIA") {
    const map = captured.get(msg.tabId);
    const items = map ? Array.from(map.values()) : [];
    items.sort((a, b) => Number(b.isMaster) - Number(a.isMaster) || b.ts - a.ts);
    sendResponse({ items });
    return true;
  }
  if (msg.type === "CLEAR_MEDIA") {
    captured.delete(msg.tabId);
    updateBadge(msg.tabId);
    sendResponse({ ok: true });
    return true;
  }
  return false;
});
