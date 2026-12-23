const API_BASE = "http://127.0.0.1:5000";

const urlInput = document.getElementById("url");
const dirInput = document.getElementById("output_dir");
const formatSel = document.getElementById("format");
const containerSel = document.getElementById("container");
const modeVideoBtn = document.getElementById("mode-video");
const modeAudioBtn = document.getElementById("mode-audio");
const formatField = document.getElementById("format-field");
const containerField = document.getElementById("container-field");
const h264Row = document.getElementById("h264-row");

const h264Toggle = document.getElementById("h264-compat");
const sessionCookiesToggle = document.getElementById("session-cookies");
const browserCookiesSel = document.getElementById("browser-cookies");
const cookiesFileInput = document.getElementById("cookies-file");

const btnBrowse = document.getElementById("btn-browse");
const btnBrowseCookies = document.getElementById("btn-browse-cookies");
const btnDownload = document.getElementById("btn-download");
const themeBtn = document.getElementById("theme-btn");
const openWebBtn = document.getElementById("open-web-btn");

const backendStatusPill = document.getElementById("backend-status");
const backendStatusText = document.getElementById("backend-status-text");
const detectionBanner = document.getElementById("detection-banner");
const detectionIcon = document.getElementById("detection-icon");
const detectionText = document.getElementById("detection-text");

const infoBox = document.getElementById("info-box");
const infoThumb = document.getElementById("info-thumb");
const infoTitle = document.getElementById("info-title");
const infoSize = document.getElementById("info-size");
const infoDuration = document.getElementById("info-duration");
const infoCount = document.getElementById("info-count");
const metaSizeWrapper = document.getElementById("meta-size-wrapper");
const metaDurationWrapper = document.getElementById("meta-duration-wrapper");
const metaCountWrapper = document.getElementById("meta-count-wrapper");

const playlistBadge = document.getElementById("playlist-badge");
const playlistBadgeText = document.getElementById("playlist-badge-text");
const playlistCard = document.getElementById("playlist-card");
const playlistModeField = document.getElementById("playlist-mode-field");
const playlistModeSel = document.getElementById("playlist-mode");
const playlistSubfolderToggle = document.getElementById("playlist-subfolder");
const playlistSubfolderRow = document.getElementById("playlist-subfolder-row");

const progressBox = document.getElementById("progress-box");
const progressBar = document.getElementById("progress-bar");
const progressPct = document.getElementById("progress-percent");
const progressStat = document.getElementById("progress-status");
const progressCurrentItem = document.getElementById("progress-current-item");
const metaSpeed = document.getElementById("meta-speed");
const metaEta = document.getElementById("meta-eta");
const metaPlaylistProgress = document.getElementById("meta-playlist-progress");
const metaPlaylistItem = document.getElementById("meta-playlist-item");
const msg = document.getElementById("msg");

// Áudio + Vídeo é sempre o modo inicial padrão ao abrir um vídeo novo
let audioOnly = false;
// "auto" segue o Modo Escuro/Claro do Chrome/Windows; ou "dark" / "light" quando alternado manualmente
let themePref = "auto";
let backendOnline = false;
let currentPlaylistData = null;
let detectedTabContext = null;
let infoTimer = null;
let uiPollTimer = null;

function getExtraMediaContext(url) {
  if (!detectedTabContext || !url || url !== detectedTabContext.matchedInputUrl) {
    return {};
  }
  return {
    direct_url: detectedTabContext.directMediaUrl || "",
    embed_url: detectedTabContext.embedUrl || "",
    referer_url: detectedTabContext.refererUrl || "",
    page_title: detectedTabContext.mediaTitle || "",
    page_thumbnail: detectedTabContext.mediaPoster || "",
    page_duration: detectedTabContext.mediaDuration || 0
  };
}

function isEffectiveLightTheme() {
  if (themePref === "light") return true;
  if (themePref === "dark") return false;
  return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
}

function applyThemePreference() {
  const root = document.documentElement;
  root.classList.remove("force-light", "force-dark");
  if (themePref === "light") root.classList.add("force-light");
  if (themePref === "dark") root.classList.add("force-dark");

  const lightNow = isEffectiveLightTheme();
  themeBtn.textContent = lightNow ? "☀" : "☾";
  themeBtn.title =
    themePref === "auto"
      ? `Tema automático do navegador (${lightNow ? "Claro" : "Escuro"}) — clique para alternar`
      : `Tema fixado (${lightNow ? "Claro" : "Escuro"}) — clique para alternar`;
}

function setAudioOnlyMode(isAudio) {
  audioOnly = Boolean(isAudio);
  modeVideoBtn.classList.toggle("active", !audioOnly);
  modeAudioBtn.classList.toggle("active", audioOnly);

  formatField.style.opacity = audioOnly ? "0.35" : "1";
  formatField.style.pointerEvents = audioOnly ? "none" : "";
  containerField.style.opacity = audioOnly ? "0.35" : "1";
  containerField.style.pointerEvents = audioOnly ? "none" : "";
  h264Row.style.opacity = audioOnly ? "0.35" : "1";
  h264Row.style.pointerEvents = audioOnly ? "none" : "";
}

function showMsg(text, type) {
  msg.textContent = text;
  msg.className = "msg " + type;
}

function hideMsg() {
  msg.className = "msg";
}

function fmtBytes(bytes) {
  if (bytes >= 1073741824) return (bytes / 1073741824).toFixed(2) + " GB";
  if (bytes >= 1048576) return (bytes / 1048576).toFixed(1) + " MB";
  return (bytes / 1024).toFixed(0) + " KB";
}

function fmtDuration(seconds) {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  if (h > 0) return `${h}h ${m}m ${s}s`;
  if (m > 0) return `${m}m ${s}s`;
  return `${s}s`;
}

function fmtEta(seconds) {
  if (!seconds) return "—";
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

function fmtSpeed(speedKb) {
  if (!speedKb) return "—";
  if (speedKb >= 1024) return (speedKb / 1024).toFixed(1) + " MB/s";
  return speedKb.toFixed(0) + " KB/s";
}

function resetPlaylistState() {
  playlistBadge.style.display = "none";
  playlistCard.style.display = "none";
  metaCountWrapper.style.display = "none";
  metaSizeWrapper.style.display = "";
  metaDurationWrapper.style.display = "";
  currentPlaylistData = null;
  btnDownload.textContent = "Baixar agora";
}

function updateSubfolderVisibility() {
  const isPlaylistSelected = playlistModeSel.value === "playlist";
  playlistSubfolderRow.style.display = isPlaylistSelected ? "flex" : "none";
}

async function savePreferences() {
  await chrome.storage.local.set({
    outputDir: dirInput.value.trim(),
    format: formatSel.value,
    container: containerSel.value,
    h264Compat: h264Toggle.checked,
    sessionCookies: sessionCookiesToggle.checked,
    browserCookies: browserCookiesSel.value,
    cookiesFile: cookiesFileInput.value.trim(),
    playlistSubfolder: playlistSubfolderToggle.checked,
    themePref
  });
}

async function checkBackendHealth() {
  try {
    const res = await fetch(`${API_BASE}/health`);
    const data = await res.json();
    if (data && data.status === "ok") {
      backendOnline = true;
      backendStatusPill.className = "status-pill online";
      backendStatusText.textContent = "Online";
      if (!dirInput.value.trim() && data.default_output_dir) {
        dirInput.value = data.default_output_dir;
        await chrome.storage.local.set({ outputDir: data.default_output_dir });
      }
      return true;
    }
  } catch {
    // Offline
  }
  backendOnline = false;
  backendStatusPill.className = "status-pill offline";
  backendStatusText.textContent = "Offline";
  return false;
}

async function getSessionCookiesIfEnabled(url, extraUrl = "") {
  if (!sessionCookiesToggle.checked || !url) return "";
  try {
    const resp = await chrome.runtime.sendMessage({ type: "EXPORT_COOKIES", url, extraUrl });
    return (resp && resp.cookiesText) || "";
  } catch {
    return "";
  }
}

async function fetchInfo(forceSingle = null) {
  const url = urlInput.value.trim();
  if (!url) return;

  if (!backendOnline) {
    const ok = await checkBackendHealth();
    if (!ok) {
      infoBox.classList.add("visible");
      infoTitle.textContent = "Servidor local desligado. Execute instalar_inicializacao_automatica.bat uma vez.";
      return;
    }
  }

  // Se a URL tem vídeo individual + playlist (ex: clipe no YouTube com &list=RD...),
  // respeita o seletor do usuário (que começa em "Apenas este vídeo" para links mistos)
  const hasBothVideoAndList = /[?&]v=/.test(url) && /[?&]list=/.test(url);
  let effectiveForceSingle = forceSingle;
  if (effectiveForceSingle === null) {
    effectiveForceSingle = false;
  }

  infoBox.classList.add("visible");
  infoThumb.classList.remove("visible");
  infoThumb.src = "";
  infoTitle.textContent = "Consultando informações do vídeo...";
  infoSize.textContent = "—";
  infoDuration.textContent = "—";
  infoCount.textContent = "—";

  if (forceSingle === null) {
    resetPlaylistState();
  }

  const extraCtx = getExtraMediaContext(url);
  const cookiesText = await getSessionCookiesIfEnabled(url, extraCtx.direct_url || extraCtx.embed_url || "");

  try {
    const res = await fetch(`${API_BASE}/info`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url,
        format: formatSel.value,
        audio_only: audioOnly,
        browser_cookies: browserCookiesSel.value,
        cookies_file: cookiesFileInput.value.trim(),
        cookies_text: cookiesText,
        force_single: Boolean(effectiveForceSingle),
        ...extraCtx
      })
    });

    const data = await res.json();
    if (data.error) {
      infoTitle.textContent = (data.temporary_link || data.unsupported_url || data.need_play)
        ? data.error
        : "Não foi possível ler metadados.";
      infoDuration.textContent =
        data.error.toLowerCase().includes("membro") ||
        data.error.toLowerCase().includes("log in") ||
        data.error.toLowerCase().includes("cookies")
          ? "Ative Cookies nas opções avançadas"
          : "—";
      return;
    }

    if (data.is_playlist) {
      currentPlaylistData = data;
      playlistBadge.style.display = "inline-flex";
      playlistBadgeText.textContent = `Playlist (${data.playlist_count} vídeos)`;
      playlistCard.style.display = "block";

      if (data.has_single_video || hasBothVideoAndList) {
        playlistModeField.style.display = "block";
        // Para clipes abertos dentro de Mix/Playlist, sugere "apenas este vídeo" por padrão na 1ª consulta
        if (forceSingle === null) {
          playlistModeSel.value = "single";
          updateSubfolderVisibility();
          fetchInfo(true);
          return;
        }
      } else {
        playlistModeField.style.display = "none";
        playlistModeSel.value = "playlist";
      }

      updateSubfolderVisibility();
      infoTitle.textContent = data.title || "Playlist";
      metaSizeWrapper.style.display = "none";
      metaDurationWrapper.style.display = "none";
      metaCountWrapper.style.display = "";
      infoCount.textContent = `${data.playlist_count} vídeos`;
      btnDownload.textContent = `Baixar Playlist (${data.playlist_count} vídeos)`;

      if (data.thumbnail) {
        infoThumb.src = data.thumbnail;
        infoThumb.onload = () => infoThumb.classList.add("visible");
        infoThumb.onerror = () => infoThumb.classList.remove("visible");
      }
    } else {
      infoTitle.textContent = data.title || "Vídeo pronto para download";
      metaSizeWrapper.style.display = "";
      metaDurationWrapper.style.display = "";
      metaCountWrapper.style.display = "none";

      infoSize.textContent = data.filesize
        ? (data.approximate ? "~" : "") + fmtBytes(data.filesize)
        : "Variável";
      infoDuration.textContent = data.duration ? fmtDuration(data.duration) : "—";

      if (currentPlaylistData) {
        playlistBadge.style.display = "inline-flex";
        playlistCard.style.display = "block";
        updateSubfolderVisibility();
        btnDownload.textContent = "Baixar Este Vídeo";
      } else {
        btnDownload.textContent = "Baixar agora";
      }

      if (data.thumbnail) {
        infoThumb.src = data.thumbnail;
        infoThumb.onload = () => infoThumb.classList.add("visible");
        infoThumb.onerror = () => infoThumb.classList.remove("visible");
      }
    }
  } catch {
    infoTitle.textContent = "Servidor local indisponível.";
  }
}

function renderProgressData(data) {
  if (!data) return;
  if (data.status === "not_found") {
    stopUiPolling();
    btnDownload.disabled = false;
    progressBox.classList.remove("visible");
    progressCurrentItem.style.display = "none";
    metaPlaylistProgress.style.display = "none";
    chrome.storage.local.remove("activeDownload");
    return;
  }

  progressBox.classList.add("visible");

  if (data.status === "downloading") {
    btnDownload.disabled = true;
    if (data.is_playlist) {
      progressStat.textContent = "Baixando playlist...";
      if (data.playlist_index) {
        metaPlaylistProgress.style.display = "";
        metaPlaylistItem.textContent = `${data.playlist_index}/${data.playlist_count || "?"}`;
      }
      if (data.video_title) {
        progressCurrentItem.style.display = "block";
        progressCurrentItem.textContent = `▶ [${data.playlist_index || "?"}/${data.playlist_count || "?"}] ${data.video_title}`;
      }
    } else {
      progressStat.textContent = "Baixando...";
      metaPlaylistProgress.style.display = "none";
      progressCurrentItem.style.display = "none";
    }
    progressBar.style.width = `${data.percent || 0}%`;
    progressPct.textContent = `${data.percent || 0}%`;
    metaSpeed.textContent = fmtSpeed(data.speed);
    metaEta.textContent = fmtEta(data.eta);
  } else if (data.status === "item_finished") {
    btnDownload.disabled = true;
    progressStat.textContent = `Vídeo ${data.playlist_index || "?"} de ${data.playlist_count || "?"} concluído`;
    progressBar.style.width = "100%";
    progressPct.textContent = "100%";
  } else if (data.status === "remuxing") {
    btnDownload.disabled = true;
    progressStat.textContent = "Convertendo para Premiere...";
    progressBar.style.width = `${data.percent ?? 100}%`;
    progressPct.textContent = `${data.percent ?? 100}%`;
    metaSpeed.textContent = "—";
    metaEta.textContent = "—";
  } else if (data.status === "retrying") {
    btnDownload.disabled = true;
    progressStat.textContent = data.message || "Servidor ocupado (429), tentando novamente...";
    metaSpeed.textContent = "—";
    metaEta.textContent = data.retry_wait ? `${data.retry_wait}s` : "—";
  } else if (data.status === "starting") {
    btnDownload.disabled = true;
    progressStat.textContent = data.is_playlist ? "Iniciando playlist..." : "Iniciando...";
  } else if (data.status === "finished") {
    stopUiPolling();
    btnDownload.disabled = false;
    progressBar.style.width = "100%";
    progressPct.textContent = "100%";
    progressStat.textContent = "Concluído";
    metaSpeed.textContent = "—";
    metaEta.textContent = "—";
    progressCurrentItem.style.display = "none";
    metaPlaylistProgress.style.display = "none";
    showMsg(data.message || "Download concluído com sucesso!", "success");
    chrome.storage.local.remove("activeDownload");
  } else if (data.status === "error") {
    stopUiPolling();
    btnDownload.disabled = false;
    progressCurrentItem.style.display = "none";
    metaPlaylistProgress.style.display = "none";
    showMsg("Erro: " + (data.message || "Falha no download"), "error");
    chrome.storage.local.remove("activeDownload");
  }
}

function stopUiPolling() {
  if (uiPollTimer) {
    clearInterval(uiPollTimer);
    uiPollTimer = null;
  }
}

function startUiPolling(downloadId) {
  stopUiPolling();
  uiPollTimer = setInterval(async () => {
    try {
      const res = await fetch(`${API_BASE}/progress/${downloadId}`);
      const data = await res.json();
      renderProgressData(data);
    } catch {
      stopUiPolling();
      btnDownload.disabled = false;
      showMsg("Perda de conexão com o backend local.", "error");
    }
  }, 750);
}

// Eventos de UI
modeVideoBtn.addEventListener("click", () => {
  if (!audioOnly) return;
  setAudioOnlyMode(false);
  if (urlInput.value.trim()) {
    fetchInfo(currentPlaylistData ? playlistModeSel.value === "single" : null);
  }
});

modeAudioBtn.addEventListener("click", () => {
  if (audioOnly) return;
  setAudioOnlyMode(true);
  if (urlInput.value.trim()) {
    fetchInfo(currentPlaylistData ? playlistModeSel.value === "single" : null);
  }
});

formatSel.addEventListener("change", () => {
  savePreferences();
  if (urlInput.value.trim()) {
    fetchInfo(currentPlaylistData ? playlistModeSel.value === "single" : null);
  }
});

containerSel.addEventListener("change", savePreferences);
dirInput.addEventListener("change", savePreferences);
h264Toggle.addEventListener("change", savePreferences);
playlistSubfolderToggle.addEventListener("change", savePreferences);
browserCookiesSel.addEventListener("change", () => {
  savePreferences();
  if (urlInput.value.trim()) fetchInfo(currentPlaylistData ? playlistModeSel.value === "single" : null);
});
cookiesFileInput.addEventListener("change", savePreferences);

sessionCookiesToggle.addEventListener("change", () => {
  savePreferences();
  if (urlInput.value.trim()) fetchInfo(currentPlaylistData ? playlistModeSel.value === "single" : null);
});

playlistModeSel.addEventListener("change", () => {
  updateSubfolderVisibility();
  if (playlistModeSel.value === "single") {
    fetchInfo(true);
  } else {
    fetchInfo(false);
  }
});

urlInput.addEventListener("input", () => {
  clearTimeout(infoTimer);
  hideMsg();
  infoBox.classList.remove("visible");
  infoThumb.classList.remove("visible");
  resetPlaylistState();
  infoTimer = setTimeout(() => {
    if (urlInput.value.trim()) fetchInfo(null);
  }, 700);
});

themeBtn.addEventListener("click", () => {
  // Alterna entre Claro e Escuro a partir do tema atual (respeitando auto inicialmente)
  themePref = isEffectiveLightTheme() ? "dark" : "light";
  applyThemePreference();
  savePreferences();
});

if (window.matchMedia) {
  window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => {
    if (themePref === "auto") applyThemePreference();
  });
}

openWebBtn.addEventListener("click", () => {
  chrome.tabs.create({ url: API_BASE });
});

btnBrowse.addEventListener("click", async () => {
  await savePreferences();
  const resp = await chrome.runtime.sendMessage({ type: "BROWSE_FOLDER" });
  if (resp && resp.folder) {
    dirInput.value = resp.folder;
  } else if (resp && resp.error) {
    showMsg(resp.error, "error");
  }
});

btnBrowseCookies.addEventListener("click", async () => {
  await savePreferences();
  const resp = await chrome.runtime.sendMessage({ type: "BROWSE_COOKIES_FILE" });
  if (resp && resp.file) {
    cookiesFileInput.value = resp.file;
  } else if (resp && resp.error) {
    showMsg(resp.error, "error");
  }
});

chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== "local") return;
  if (changes.outputDir && changes.outputDir.newValue) {
    dirInput.value = changes.outputDir.newValue;
  }
  if (changes.cookiesFile && changes.cookiesFile.newValue) {
    cookiesFileInput.value = changes.cookiesFile.newValue;
  }
});

btnDownload.addEventListener("click", async () => {
  hideMsg();
  const url = urlInput.value.trim();
  if (!url) {
    showMsg("Informe ou abra uma página com vídeo.", "error");
    return;
  }

  await savePreferences();

  const isPlaylistMode = playlistCard.style.display !== "none" && playlistModeSel.value === "playlist";
  const extraCtx = getExtraMediaContext(url);
  const cookiesText = await getSessionCookiesIfEnabled(url, extraCtx.direct_url || extraCtx.embed_url || "");

  btnDownload.disabled = true;
  progressBox.classList.add("visible");
  progressBar.style.width = "0%";
  progressPct.textContent = "0%";
  progressStat.textContent = isPlaylistMode ? "Iniciando playlist..." : "Iniciando...";
  metaSpeed.textContent = "—";
  metaEta.textContent = "—";
  progressCurrentItem.style.display = "none";
  metaPlaylistProgress.style.display = "none";

  try {
    const res = await fetch(`${API_BASE}/download`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url,
        output_dir: dirInput.value.trim(),
        format: formatSel.value,
        container: containerSel.value,
        audio_only: audioOnly,
        browser_cookies: browserCookiesSel.value,
        cookies_file: cookiesFileInput.value.trim(),
        cookies_text: cookiesText,
        h264_compat: h264Toggle.checked,
        download_playlist: isPlaylistMode,
        create_subfolder: playlistSubfolderToggle.checked,
        ...extraCtx
      })
    });

    const data = await res.json();
    if (data.error) {
      showMsg(data.error, "error");
      btnDownload.disabled = false;
      return;
    }

    await chrome.runtime.sendMessage({
      type: "TRACK_DOWNLOAD",
      downloadId: data.download_id,
      url,
      isPlaylist: isPlaylistMode
    });

    startUiPolling(data.download_id);
  } catch {
    showMsg("Não foi possível conectar ao servidor local (127.0.0.1:5000).", "error");
    btnDownload.disabled = false;
  }
});

// Inicialização ao abrir o pop-up
(async function initPopup() {
  // 1. Restaura preferências salvas (mantendo Áudio + Vídeo como padrão sempre)
  const prefs = await chrome.storage.local.get([
    "outputDir",
    "format",
    "container",
    "h264Compat",
    "sessionCookies",
    "browserCookies",
    "cookiesFile",
    "playlistSubfolder",
    "themePref",
    "activeDownload"
  ]);

  setAudioOnlyMode(false);

  if (prefs.outputDir) dirInput.value = prefs.outputDir;
  if (prefs.format) formatSel.value = prefs.format;
  if (prefs.container) containerSel.value = prefs.container;
  if (typeof prefs.h264Compat === "boolean") h264Toggle.checked = prefs.h264Compat;
  if (typeof prefs.sessionCookies === "boolean") sessionCookiesToggle.checked = prefs.sessionCookies;
  if (prefs.browserCookies) browserCookiesSel.value = prefs.browserCookies;
  if (prefs.cookiesFile) cookiesFileInput.value = prefs.cookiesFile;
  if (typeof prefs.playlistSubfolder === "boolean") playlistSubfolderToggle.checked = prefs.playlistSubfolder;

  if (prefs.themePref === "light" || prefs.themePref === "dark" || prefs.themePref === "auto") {
    themePref = prefs.themePref;
  }
  applyThemePreference();

  // 2. Verifica saúde do servidor local e pasta padrão Downloads
  await checkBackendHealth();

  // 3. Reconecta caso já exista download em andamento em segundo plano
  if (prefs.activeDownload && prefs.activeDownload.download_id) {
    const st = prefs.activeDownload.status;
    if (["starting", "downloading", "item_finished", "remuxing", "retrying"].includes(st)) {
      renderProgressData(prefs.activeDownload);
      startUiPolling(prefs.activeDownload.download_id);
    }
  } else if (backendOnline) {
    try {
      const activeRes = await fetch(`${API_BASE}/downloads/active`);
      const activeData = await activeRes.json();
      if (activeData.active && activeData.active.length > 0) {
        const latest = activeData.active[activeData.active.length - 1];
        renderProgressData(latest);
        startUiPolling(latest.download_id);
      }
    } catch {
      // Ignora
    }
  }

  // 4. Captura automaticamente o vídeo da aba ativa
  const tabInfo = await chrome.runtime.sendMessage({ type: "GET_ACTIVE_TAB_INFO" });
  if (tabInfo && tabInfo.detected && (tabInfo.videoUrl || tabInfo.pageUrl)) {
    const detectedUrl = tabInfo.videoUrl || tabInfo.pageUrl;
    detectedTabContext = {
      matchedInputUrl: detectedUrl,
      pageUrl: tabInfo.pageUrl || "",
      embedUrl: tabInfo.embedUrl || "",
      directMediaUrl: tabInfo.directMediaUrl || "",
      refererUrl: tabInfo.refererUrl || tabInfo.pageUrl || "",
      mediaTitle: tabInfo.mediaTitle || "",
      mediaPoster: tabInfo.mediaPoster || "",
      mediaDuration: tabInfo.mediaDuration || 0
    };
    detectionBanner.classList.add("detected");
    detectionIcon.textContent = "✓";
    detectionText.textContent = "Vídeo detectado nesta aba";
    urlInput.value = detectedUrl;
    if (backendOnline) {
      fetchInfo(null);
    }
  } else {
    detectedTabContext = null;
    detectionBanner.classList.remove("detected");
    detectionIcon.textContent = "○";
    detectionText.textContent = "Cole uma URL de vídeo abaixo";
  }
})();
