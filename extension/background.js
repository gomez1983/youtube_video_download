const API_BASE = "http://127.0.0.1:5000";
const OFFLINE_MSG = "O servidor local do YT/DL está desligado. Execute instalar_inicializacao_automatica.bat na pasta do projeto para religá-lo.";

// Diferencia servidor desligado de falha ao abrir a janela nativa
async function browseErrorMessage(fallback) {
  try {
    await fetch(`${API_BASE}/health`);
    return fallback;
  } catch {
    return OFFLINE_MSG;
  }
}

const ACTIVE_ICONS = {
  16: "icons/icon-active-16.png",
  32: "icons/icon-active-32.png",
  48: "icons/icon-active-48.png",
  128: "icons/icon-active-128.png"
};

const INACTIVE_ICONS = {
  16: "icons/icon-inactive-16.png",
  32: "icons/icon-inactive-32.png",
  48: "icons/icon-inactive-48.png",
  128: "icons/icon-inactive-128.png"
};

let pollInterval = null;
let tabStateQueue = Promise.resolve();

function enqueueTabStateOp(fn) {
  tabStateQueue = tabStateQueue.then(fn).catch(() => {});
  return tabStateQueue;
}

// Checagem instantânea por URL para acender o ícone imediatamente na troca de aba/URL
function quickDetectByUrl(rawUrl) {
  if (!rawUrl || !/^https?:\/\//i.test(rawUrl)) {
    return { known: true, detected: false, videoUrl: null };
  }
  let u;
  try {
    u = new URL(rawUrl);
  } catch {
    return { known: true, detected: false, videoUrl: null };
  }

  const host = u.hostname.replace(/^www\./i, "").toLowerCase();
  const path = u.pathname;

  if (host === "youtube.com" || host === "m.youtube.com" || host === "music.youtube.com") {
    const ok =
      (path === "/watch" && u.searchParams.has("v")) ||
      path.startsWith("/shorts/") ||
      (path === "/playlist" && u.searchParams.has("list")) ||
      path.startsWith("/live/");
    return { known: true, detected: ok, videoUrl: ok ? rawUrl : null };
  }
  if (host === "youtu.be") {
    const ok = path.length > 1;
    return { known: true, detected: ok, videoUrl: ok ? rawUrl : null };
  }
  if (host === "instagram.com") {
    const ok = /^\/(reel|reels|p|tv|stories)\//i.test(path);
    return { known: true, detected: ok, videoUrl: ok ? rawUrl : null };
  }
  if (host === "tiktok.com" || host.endsWith(".tiktok.com")) {
    const ok = /\/(video|photo)\/\d+/i.test(path) || host === "vm.tiktok.com" || host === "vt.tiktok.com";
    return { known: true, detected: ok, videoUrl: ok ? rawUrl : null };
  }
  if (host === "vimeo.com") {
    const ok = /^\/\d+/.test(path) || /^\/channels\/[^/]+\/\d+/.test(path);
    return { known: true, detected: ok, videoUrl: ok ? rawUrl : null };
  }
  if (host === "globoplay.globo.com") {
    const ok = /\/v\/\d+/.test(path);
    return { known: true, detected: ok, videoUrl: ok ? rawUrl : null };
  }
  if (host === "dailymotion.com" || host === "dai.ly") {
    const ok = host === "dai.ly" ? path.length > 1 : /^\/video\/[a-zA-Z0-9]+/i.test(path);
    return { known: true, detected: ok, videoUrl: ok ? rawUrl : null };
  }
  if (host === "oxeanimes.com.br") {
    const type = (u.searchParams.get("type") || "").toLowerCase();
    const isSeries = u.searchParams.has("series") || type === "series" || type === "serie" || type === "animes";
    if (path.startsWith("/watch-movie") && !isSeries) {
      return { known: true, detected: true, videoUrl: rawUrl };
    }
    return { known: false, detected: false, videoUrl: null };
  }

  return { known: false, detected: false, videoUrl: null };
}

async function getTabStateMap() {
  const data = await chrome.storage.session.get("tabStates");
  return data.tabStates || {};
}

async function setTabState(tabId, state) {
  const map = await getTabStateMap();
  map[String(tabId)] = state;
  await chrome.storage.session.set({ tabStates: map });
  await updateTabActionUI(tabId, state);
}

async function removeTabState(tabId) {
  const map = await getTabStateMap();
  delete map[String(tabId)];
  await chrome.storage.session.set({ tabStates: map });
}

async function updateTabActionUI(tabId, state) {
  if (!tabId || tabId < 0) return;
  const detected = Boolean(state && state.detected);

  try {
    await chrome.action.setIcon({
      tabId,
      path: detected ? ACTIVE_ICONS : INACTIVE_ICONS
    });

    // Verifica se há download global em andamento antes de definir o badge da aba
    const { activeDownload } = await chrome.storage.local.get("activeDownload");
    const isDownloading = activeDownload && ["starting", "downloading", "item_finished", "remuxing", "retrying"].includes(activeDownload.status);

    if (isDownloading) {
      const pct = activeDownload.percent ? `${Math.round(activeDownload.percent)}%` : "...";
      await chrome.action.setBadgeText({ tabId, text: pct });
      await chrome.action.setBadgeBackgroundColor({ tabId, color: "#a8c7fa" });
      if (chrome.action.setBadgeTextColor) {
        await chrome.action.setBadgeTextColor({ tabId, color: "#062e6f" });
      }
    } else if (detected) {
      await chrome.action.setBadgeText({ tabId, text: "ON" });
      await chrome.action.setBadgeBackgroundColor({ tabId, color: "#a8c7fa" });
      if (chrome.action.setBadgeTextColor) {
        await chrome.action.setBadgeTextColor({ tabId, color: "#062e6f" });
      }
    } else {
      await chrome.action.setBadgeText({ tabId, text: "" });
    }

    await chrome.action.setTitle({
      tabId,
      title: detected
        ? "YT/DL — Vídeo detectado! Clique para baixar"
        : "YT/DL — Clique para abrir ou colar URL de vídeo"
    });
  } catch {
    // A aba pode ter sido fechada antes da atualização concluir
  }
}

async function refreshAllTabsBadge() {
  try {
    const tabs = await chrome.tabs.query({});
    const map = await getTabStateMap();
    for (const tab of tabs) {
      if (tab.id) {
        await updateTabActionUI(tab.id, map[String(tab.id)] || { detected: false });
      }
    }
  } catch {
    // Ignora falhas transitórias de abas
  }
}

// Eventos de abas
chrome.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
  const url = changeInfo.url || tab.url;
  if (!url) return;

  if (changeInfo.status === "loading" || changeInfo.url) {
    const quick = quickDetectByUrl(url);
    if (quick.known) {
      await setTabState(tabId, {
        detected: quick.detected,
        videoUrl: quick.videoUrl,
        pageUrl: url
      });
    } else if (changeInfo.url) {
      // URL mudou em site genérico: aguarda nova confirmação do content script
      await setTabState(tabId, {
        detected: false,
        videoUrl: null,
        pageUrl: url
      });
    }
  }
});

chrome.tabs.onActivated.addListener(async ({ tabId }) => {
  try {
    const tab = await chrome.tabs.get(tabId);
    const map = await getTabStateMap();
    const existing = map[String(tabId)];
    if (existing && existing.pageUrl === tab.url) {
      await updateTabActionUI(tabId, existing);
    } else if (tab.url) {
      const quick = quickDetectByUrl(tab.url);
      const nextState = {
        detected: quick.detected,
        videoUrl: quick.videoUrl,
        pageUrl: tab.url
      };
      await setTabState(tabId, nextState);
    }
  } catch {
    // Aba indisponível
  }
});

chrome.tabs.onRemoved.addListener((tabId) => {
  removeTabState(tabId);
});

// Exporta cookies da sessão do navegador no formato Netscape compatível com yt-dlp (MozillaCookieJar)
async function exportCookiesForUrl(targetUrl, extraUrl = "") {
  const urlsToProcess = [targetUrl, extraUrl].filter(Boolean);
  const relevantDomains = new Set();

  for (const raw of urlsToProcess) {
    let u;
    try {
      u = new URL(raw);
    } catch {
      continue;
    }
    const host = u.hostname.replace(/^www\./i, "").toLowerCase();
    const baseParts = host.split(".");
    const rootDomain = (baseParts.length >= 3 && baseParts[baseParts.length - 1].length === 2 && baseParts[baseParts.length - 2].length <= 3)
      ? baseParts.slice(-3).join(".")
      : (baseParts.length >= 2 ? baseParts.slice(-2).join(".") : host);

    relevantDomains.add(host);
    relevantDomains.add(rootDomain);
    if (host.includes("youtube.com") || host === "youtu.be") {
      relevantDomains.add("youtube.com");
      relevantDomains.add("google.com");
    } else if (host.includes("globoplay") || host.includes("globo.com")) {
      relevantDomains.add("globo.com");
    }
  }

  if (relevantDomains.size === 0) return "";

  const allCookies = await chrome.cookies.getAll({});
  const lines = ["# Netscape HTTP Cookie File"];

  for (const c of allCookies) {
    const cleanCookieDomain = (c.domain || "").replace(/^\./, "").toLowerCase();
    let matches = false;
    for (const d of relevantDomains) {
      if (cleanCookieDomain === d || cleanCookieDomain.endsWith("." + d)) {
        matches = true;
        break;
      }
    }
    if (!matches) continue;

    // Regra estrita do MozillaCookieJar do Python:
    // includeSubdomains deve ser TRUE se e somente se domain começar com "."
    const rawDomain = c.domain || "";
    const domain = (!c.hostOnly && !rawDomain.startsWith(".")) ? "." + rawDomain : rawDomain;
    const includeSubdomains = domain.startsWith(".") ? "TRUE" : "FALSE";
    const path = c.path || "/";
    const secure = c.secure ? "TRUE" : "FALSE";
    const expires = c.expirationDate ? String(Math.floor(c.expirationDate)) : "0";
    const name = (c.name || "").replace(/[\t\r\n]/g, "");
    const value = (c.value || "").replace(/[\t\r\n]/g, "");

    if (!name) continue;
    lines.push(`${domain}\t${includeSubdomains}\t${path}\t${secure}\t${expires}\t${name}\t${value}`);
  }

  return lines.length > 1 ? lines.join("\n") + "\n" : "";
}

// Monitoramento em segundo plano do download atual
function startBackgroundPolling(downloadId) {
  if (pollInterval) {
    clearInterval(pollInterval);
    pollInterval = null;
  }

  pollInterval = setInterval(async () => {
    try {
      const res = await fetch(`${API_BASE}/progress/${downloadId}`);
      const data = await res.json();

      if (!data || data.status === "not_found") {
        clearInterval(pollInterval);
        pollInterval = null;
        await chrome.storage.local.remove("activeDownload");
        await refreshAllTabsBadge();
        return;
      }

      const record = { download_id: downloadId, updatedAt: Date.now(), ...data };
      await chrome.storage.local.set({ activeDownload: record });

      if (data.status === "finished") {
        clearInterval(pollInterval);
        pollInterval = null;
        await refreshAllTabsBadge();

        chrome.notifications.create(`ytdl_done_${downloadId}`, {
          type: "basic",
          iconUrl: "icons/icon-active-128.png",
          title: "YT/DL — Download concluído!",
          message: data.video_title || data.message || "Seu arquivo foi salvo na pasta escolhida."
        });
      } else if (data.status === "error") {
        clearInterval(pollInterval);
        pollInterval = null;
        await refreshAllTabsBadge();
      } else {
        await refreshAllTabsBadge();
      }
    } catch {
      clearInterval(pollInterval);
      pollInterval = null;
      await refreshAllTabsBadge();
    }
  }, 850);
}

// Mensagens entre content.js / popup.js e o background
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || !msg.type) return false;

  if (msg.type === "VIDEO_DETECTION") {
    const tabId = sender.tab && sender.tab.id;
    if (!tabId) return false;

    enqueueTabStateOp(async () => {
      const map = await getTabStateMap();
      const prev = map[String(tabId)] || {};
      const currentPageUrl = msg.pageUrl || (sender.tab && sender.tab.url) || prev.pageUrl || "";

      if (msg.isTopFrame) {
        if (msg.detected) {
          await setTabState(tabId, {
            detected: true,
            sourceFrame: "top",
            videoUrl: msg.videoUrl || currentPageUrl,
            pageUrl: currentPageUrl,
            embedUrl: msg.embedUrl || "",
            directMediaUrl: msg.directMediaUrl || "",
            refererUrl: msg.refererUrl || currentPageUrl,
            mediaTitle: msg.mediaTitle || "",
            mediaPoster: msg.mediaPoster || "",
            mediaDuration: msg.mediaDuration || 0
          });
        } else if (prev.detected && prev.sourceFrame === "sub" && prev.pageUrl === currentPageUrl) {
          // Mantém vídeo legítimo já detectado em sub-frame da mesma página, enriquecendo título/poster
          await setTabState(tabId, {
            ...prev,
            mediaTitle: msg.mediaTitle || prev.mediaTitle || "",
            mediaPoster: prev.mediaPoster || msg.mediaPoster || ""
          });
        } else {
          await setTabState(tabId, {
            detected: false,
            sourceFrame: "top",
            videoUrl: null,
            pageUrl: currentPageUrl,
            embedUrl: "",
            directMediaUrl: "",
            refererUrl: currentPageUrl,
            mediaTitle: msg.mediaTitle || "",
            mediaPoster: msg.mediaPoster || "",
            mediaDuration: 0
          });
        }
      } else if (msg.detected && (msg.videoUrl || msg.embedUrl || msg.directMediaUrl)) {
        // Sub-frame com vídeo (ex: iframe do YouTube/Vimeo ou player externo) acende a aba se o top-frame não tiver player próprio
        if (prev.detected && prev.sourceFrame === "top" && prev.pageUrl === currentPageUrl) {
          return;
        }
        const effectiveVideoUrl = msg.videoUrl || currentPageUrl || msg.embedUrl || msg.directMediaUrl;
        await setTabState(tabId, {
          detected: true,
          sourceFrame: "sub",
          videoUrl: effectiveVideoUrl,
          pageUrl: currentPageUrl,
          embedUrl: msg.embedUrl || "",
          directMediaUrl: msg.directMediaUrl || "",
          refererUrl: msg.refererUrl || msg.embedUrl || currentPageUrl,
          mediaTitle: prev.mediaTitle || "",
          mediaPoster: msg.mediaPoster || prev.mediaPoster || "",
          mediaDuration: msg.mediaDuration || prev.mediaDuration || 0
        });
      }
    });
    return false;
  }

  if (msg.type === "GET_ACTIVE_TAB_INFO") {
    (async () => {
      try {
        const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
        if (!tab || !tab.id) {
          sendResponse({ detected: false, videoUrl: "", pageUrl: "" });
          return;
        }

        // Tenta sonda ao vivo no top-frame da aba (captura o <video> atual mesmo antes do debounce)
        let liveProbe = null;
        if (tab.url && /^https?:\/\//i.test(tab.url)) {
          liveProbe = await Promise.race([
            chrome.tabs.sendMessage(tab.id, { type: "PROBE_VIDEO_NOW" }, { frameId: 0 }).catch(() => null),
            new Promise((resolve) => setTimeout(() => resolve(null), 350))
          ]);
        }

        const map = await getTabStateMap();
        let saved = map[String(tab.id)];

        if (liveProbe && liveProbe.detected) {
          saved = {
            detected: true,
            sourceFrame: "top",
            videoUrl: liveProbe.videoUrl || tab.url || "",
            pageUrl: tab.url || "",
            embedUrl: liveProbe.embedUrl || "",
            directMediaUrl: liveProbe.directMediaUrl || "",
            refererUrl: liveProbe.refererUrl || tab.url || "",
            mediaTitle: liveProbe.mediaTitle || "",
            mediaPoster: liveProbe.mediaPoster || "",
            mediaDuration: liveProbe.mediaDuration || 0
          };
          await setTabState(tab.id, saved);
        }

        const quick = quickDetectByUrl(tab.url || "");
        const hasFreshSaved = Boolean(saved && saved.pageUrl === tab.url);

        const detected = hasFreshSaved ? saved.detected : quick.detected;
        const videoUrl = (hasFreshSaved && saved.videoUrl)
          ? saved.videoUrl
          : (quick.videoUrl || "");

        sendResponse({
          tabId: tab.id,
          detected: Boolean(detected),
          videoUrl: videoUrl || "",
          pageUrl: tab.url || "",
          embedUrl: (hasFreshSaved && saved.embedUrl) || "",
          directMediaUrl: (hasFreshSaved && saved.directMediaUrl) || "",
          refererUrl: (hasFreshSaved && saved.refererUrl) || tab.url || "",
          mediaTitle: (hasFreshSaved && saved.mediaTitle) || tab.title || "",
          mediaPoster: (hasFreshSaved && saved.mediaPoster) || "",
          mediaDuration: (hasFreshSaved && saved.mediaDuration) || 0
        });
      } catch {
        sendResponse({ detected: false, videoUrl: "", pageUrl: "" });
      }
    })();
    return true;
  }

  if (msg.type === "EXPORT_COOKIES") {
    (async () => {
      try {
        const cookiesText = await exportCookiesForUrl(msg.url || "", msg.extraUrl || "");
        sendResponse({ cookiesText });
      } catch {
        sendResponse({ cookiesText: "" });
      }
    })();
    return true;
  }

  if (msg.type === "BROWSE_FOLDER") {
    // Executa pelo service worker para salvar mesmo quando a janela nativa fecha o pop-up
    (async () => {
      try {
        const res = await fetch(`${API_BASE}/browse-folder`, { method: "POST" });
        const data = await res.json();
        if (data && data.folder) {
          await chrome.storage.local.set({ outputDir: data.folder });
          sendResponse({ folder: data.folder });
        } else {
          sendResponse({ folder: null });
        }
      } catch {
        sendResponse({ error: await browseErrorMessage("Não foi possível abrir o seletor de pasta.") });
      }
    })();
    return true;
  }

  if (msg.type === "BROWSE_COOKIES_FILE") {
    (async () => {
      try {
        const res = await fetch(`${API_BASE}/browse-file`, { method: "POST" });
        const data = await res.json();
        if (data && data.file) {
          await chrome.storage.local.set({ cookiesFile: data.file });
          sendResponse({ file: data.file });
        } else {
          sendResponse({ file: null });
        }
      } catch {
        sendResponse({ error: await browseErrorMessage("Não foi possível abrir o seletor de arquivo.") });
      }
    })();
    return true;
  }

  if (msg.type === "TRACK_DOWNLOAD") {
    (async () => {
      if (msg.downloadId) {
        await chrome.storage.local.set({
          activeDownload: {
            download_id: msg.downloadId,
            url: msg.url || "",
            status: "starting",
            percent: 0,
            is_playlist: Boolean(msg.isPlaylist),
            updatedAt: Date.now()
          }
        });
        startBackgroundPolling(msg.downloadId);
      }
      sendResponse({ ok: true });
    })();
    return true;
  }

  return false;
});
