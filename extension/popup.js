const connPill = document.getElementById("connPill");
const configBox = document.getElementById("configBox");
const keyInput = document.getElementById("keyInput");
const saveKeyBtn = document.getElementById("saveKey");
const sendPageBtn = document.getElementById("sendPage");
const clearBtn = document.getElementById("clearList");
const listEl = document.getElementById("list");

let apiPort = 8787;
let apiToken = "";
let activeTab = null;

function apiBase() {
  return `http://127.0.0.1:${apiPort}/api/v1`;
}

async function loadConfig() {
  const data = await chrome.storage.local.get(["port", "token"]);
  if (data.port) apiPort = Number(data.port);
  if (data.token) apiToken = String(data.token);
  if (apiToken) keyInput.value = `${apiPort}|${apiToken}`;
}

async function checkHealth() {
  if (!apiToken) {
    connPill.textContent = "🔴 Vincular app";
    connPill.className = "pill err";
    configBox.classList.add("open");
    return false;
  }
  try {
    const res = await fetch(`${apiBase()}/health`, {
      headers: { "X-Auth-Token": apiToken },
    });
    if (res.ok) {
      connPill.textContent = "🟢 Conectado";
      connPill.className = "pill ok";
      return true;
    }
  } catch {}
  connPill.textContent = "🔴 App apagada / clave";
  connPill.className = "pill err";
  return false;
}

connPill.addEventListener("click", () => {
  configBox.classList.toggle("open");
});

saveKeyBtn.addEventListener("click", async () => {
  const raw = keyInput.value.trim();
  const parts = raw.split("|");
  if (parts.length !== 2 || !parts[0] || !parts[1]) {
    alert("Formato esperado: puerto|token (usa «Copiar clave de conexión» en Ajustes de la app).");
    return;
  }
  apiPort = Number(parts[0]) || 8787;
  apiToken = parts[1].trim();
  await chrome.storage.local.set({ port: apiPort, token: apiToken });
  const ok = await checkHealth();
  if (ok) configBox.classList.remove("open");
});

async function sendToApp(url, ctx = {}) {
  if (!apiToken) {
    configBox.classList.add("open");
    throw new Error("Vincula primero la app con tu clave.");
  }
  const context = {};
  if (ctx.referer) context.referer = ctx.referer;
  if (ctx.origin) context.origin = ctx.origin;
  if (ctx.userAgent) context.user_agent = ctx.userAgent;
  if (ctx.cookie) context.cookie = ctx.cookie;

  const res = await fetch(`${apiBase()}/downloads`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Auth-Token": apiToken,
    },
    body: JSON.stringify({ items: [{ url, context }] }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

function resolveUrl(base, rel) {
  return new URL(rel, base).href;
}

function pickBestVariant(m3u8Text, baseUrl) {
  const lines = m3u8Text.split(/\r?\n/).map((l) => l.trim());
  let bestUrl = null;
  let bestBw = -1;
  for (let i = 0; i < lines.length; i++) {
    if (lines[i].startsWith("#EXT-X-STREAM-INF")) {
      const m = lines[i].match(/BANDWIDTH=(\d+)/i);
      const bw = m ? Number(m[1]) : 0;
      const next = lines[i + 1];
      if (next && !next.startsWith("#") && bw >= bestBw) {
        bestBw = bw;
        bestUrl = resolveUrl(baseUrl, next);
      }
    }
  }
  return bestUrl;
}

function parseSegments(m3u8Text, baseUrl) {
  const segs = [];
  for (const raw of m3u8Text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    segs.push(resolveUrl(baseUrl, line));
  }
  return segs;
}

function safeFilename(title, ext) {
  const clean = (title || "video")
    .replace(/[\\/:*?"<>|]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 80);
  return `${clean || "video"}.${ext}`;
}

async function setRefererRule(url, referer, origin) {
  if (!referer && !origin) return;
  const host = new URL(url).hostname;
  const reqHeaders = [];
  if (referer) reqHeaders.push({ header: "Referer", operation: "set", value: referer });
  if (origin) reqHeaders.push({ header: "Origin", operation: "set", value: origin });
  await chrome.declarativeNetRequest.updateSessionRules({
    removeRuleIds: [9001],
    addRules: [
      {
        id: 9001,
        priority: 1,
        action: { type: "modifyHeaders", requestHeaders: reqHeaders },
        condition: { urlFilter: `||${host}/`, resourceTypes: ["xmlhttprequest", "other"] },
      },
    ],
  });
}

async function clearRefererRule() {
  await chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds: [9001] }).catch(() => {});
}

async function downloadInChrome(item, statusEl) {
  if (item.kind !== "HLS") {
    statusEl.textContent = "Iniciando descarga directa en Chrome…";
    await chrome.downloads.download({
      url: item.url,
      filename: safeFilename(activeTab?.title, item.kind.toLowerCase()),
    });
    statusEl.textContent = "✔ Guardando en Descargas";
    return;
  }

  statusEl.textContent = "Leyendo lista HLS en Chrome…";
  const refOrigin = item.origin || (item.referer ? new URL(item.referer).origin : "");
  await setRefererRule(item.url, item.referer, refOrigin);
  const fetchOpts = { credentials: "include" };
  try {
    let playlistUrl = item.url;
    let res0 = await fetch(playlistUrl, fetchOpts);
    if (!res0.ok) throw new Error(`HTTP ${res0.status} al leer lista HLS`);
    let text = await res0.text();
    const variant = pickBestVariant(text, playlistUrl);
    if (variant) {
      playlistUrl = variant;
      await setRefererRule(playlistUrl, item.referer, refOrigin);
      res0 = await fetch(playlistUrl, fetchOpts);
      if (!res0.ok) throw new Error(`HTTP ${res0.status} al leer variante HLS`);
      text = await res0.text();
    }
    if (/#EXT-X-KEY:.*METHOD=AES-128/i.test(text)) {
      throw new Error("Este stream usa cifrado AES-128; usa «Enviar a Descargador».");
    }
    const segs = parseSegments(text, playlistUrl);
    if (!segs.length) throw new Error("No se encontraron segmentos en la lista HLS.");
    await setRefererRule(segs[0], item.referer, refOrigin);

    const chunks = new Array(segs.length);
    let done = 0;
    let cursor = 0;
    const concurrency = 6;

    async function worker() {
      while (cursor < segs.length) {
        const idx = cursor++;
        const res = await fetch(segs[idx], fetchOpts);
        if (!res.ok) throw new Error(`Error HTTP ${res.status} en segmento ${idx + 1}`);
        chunks[idx] = await res.arrayBuffer();
        done++;
        const pct = Math.round((done * 100) / segs.length);
        statusEl.textContent = `Bajando en Chrome: ${pct}% (${done}/${segs.length})`;
      }
    }

    await Promise.all(Array.from({ length: Math.min(concurrency, segs.length) }, worker));
    statusEl.textContent = "Uniendo video…";
    const blob = new Blob(chunks, { type: "video/mp2t" });
    const blobUrl = URL.createObjectURL(blob);
    await chrome.downloads.download({
      url: blobUrl,
      filename: safeFilename(activeTab?.title, "ts"),
    });
    statusEl.textContent = "✔ Video guardado en Descargas";
    setTimeout(() => URL.revokeObjectURL(blobUrl), 60_000);
  } finally {
    await clearRefererRule();
  }
}

function shortName(url) {
  try {
    const u = new URL(url);
    const tail = u.pathname.split("/").filter(Boolean).pop() || u.hostname;
    return `${tail} · ${u.hostname}`;
  } catch {
    return url.slice(0, 60);
  }
}

function renderList(items) {
  listEl.innerHTML = "";
  if (!items.length) {
    listEl.innerHTML =
      '<div class="empty">No se han detectado streams aún en esta pestaña.<br>Dale <b>Play</b> al video y vuelve a abrir este icono, o usa <b>«Enviar esta página»</b>.</div>';
    return;
  }
  for (const item of items) {
    const card = document.createElement("div");
    card.className = "card";
    const refHost = item.referer ? (() => { try { return new URL(item.referer).hostname; } catch { return item.referer; } })() : "directo";
    card.innerHTML = `
      <div class="meta">
        <span class="tag">${item.kind}</span>
        <span class="name" title="${item.url}">${shortName(item.url)}</span>
      </div>
      <div class="sub">Origen: ${refHost}</div>
      <div class="actions">
        <button class="primary send-btn">⬇ Enviar a Descargador</button>
        <button class="alt chrome-btn">⚡ Bajar en Chrome</button>
      </div>
      <div class="status"></div>
    `;
    const sendBtn = card.querySelector(".send-btn");
    const chromeBtn = card.querySelector(".chrome-btn");
    const statusEl = card.querySelector(".status");

    sendBtn.addEventListener("click", async () => {
      sendBtn.disabled = true;
      statusEl.className = "status";
      statusEl.textContent = "Enviando a la app…";
      try {
        await sendToApp(item.url, item);
        statusEl.textContent = "✔ Enviado a Descargador";
      } catch (e) {
        statusEl.className = "status err";
        statusEl.textContent = `✖ ${e.message}`;
        sendBtn.disabled = false;
      }
    });

    chromeBtn.addEventListener("click", async () => {
      chromeBtn.disabled = true;
      statusEl.className = "status";
      try {
        await downloadInChrome(item, statusEl);
      } catch (e) {
        statusEl.className = "status err";
        statusEl.textContent = `✖ ${e.message}`;
        chromeBtn.disabled = false;
      }
    });

    listEl.appendChild(card);
  }
}

sendPageBtn.addEventListener("click", async () => {
  if (!activeTab?.url) return;
  sendPageBtn.disabled = true;
  const orig = sendPageBtn.textContent;
  sendPageBtn.textContent = "Enviando…";
  try {
    await sendToApp(activeTab.url, { referer: activeTab.url, userAgent: navigator.userAgent });
    sendPageBtn.textContent = "✔ Enviado";
  } catch (e) {
    alert(`No se pudo enviar: ${e.message}`);
    sendPageBtn.textContent = orig;
    sendPageBtn.disabled = false;
  }
});

clearBtn.addEventListener("click", async () => {
  if (!activeTab) return;
  await chrome.runtime.sendMessage({ type: "CLEAR_MEDIA", tabId: activeTab.id });
  renderList([]);
});

(async () => {
  await loadConfig();
  checkHealth();
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  activeTab = tab || null;
  if (!activeTab) return;
  const res = await chrome.runtime.sendMessage({ type: "GET_MEDIA", tabId: activeTab.id });
  renderList((res && res.items) || []);
})();
