// Detector leve de vídeos na aba atual (sites suportados pelo yt-dlp + players HTML5/embeds)
(() => {
  const isTopFrame = window === window.top;
  let lastPayloadKey = "";
  let debounceTimer = null;

  const EMBED_PATTERNS = [
    { re: /(?:https?:)?\/\/(?:www\.)?youtube(?:-nocookie)?\.com\/embed\/([a-zA-Z0-9_-]{11})/i, toUrl: (m) => `https://www.youtube.com/watch?v=${m[1]}` },
    { re: /(?:https?:)?\/\/player\.vimeo\.com\/video\/(\d+)/i, toUrl: (m) => `https://vimeo.com/${m[1]}` },
    { re: /(?:https?:)?\/\/(?:www\.)?dailymotion\.com\/embed\/video\/([a-zA-Z0-9]+)/i, toUrl: (m) => `https://www.dailymotion.com/video/${m[1]}` },
    { re: /(?:https?:)?\/\/clips\.twitch\.tv\/embed\?.*?clip=([a-zA-Z0-9_-]+)/i, toUrl: (m) => `https://clips.twitch.tv/${m[1]}` }
  ];

  function analyzeUrlPlatform(rawUrl) {
    let u;
    try {
      u = new URL(rawUrl);
    } catch {
      return { knownPlatform: false, detected: false, url: null };
    }

    const host = u.hostname.replace(/^www\./i, "").toLowerCase();
    const path = u.pathname;

    // Plataformas SPA conhecidas (evita acender na página inicial sem vídeo aberto)
    if (host === "youtube.com" || host === "m.youtube.com" || host === "music.youtube.com") {
      const isVideoPage =
        (path === "/watch" && u.searchParams.has("v")) ||
        path.startsWith("/shorts/") ||
        (path === "/playlist" && u.searchParams.has("list")) ||
        path.startsWith("/live/");
      return { knownPlatform: true, detected: isVideoPage, url: isVideoPage ? rawUrl : null };
    }

    if (host === "youtu.be") {
      const hasId = path.length > 1;
      return { knownPlatform: true, detected: hasId, url: hasId ? rawUrl : null };
    }

    if (host === "instagram.com") {
      const isMedia = /^\/(reel|reels|p|tv|stories)\//i.test(path);
      return { knownPlatform: true, detected: isMedia, url: isMedia ? rawUrl : null };
    }

    if (host === "tiktok.com" || host.endsWith(".tiktok.com")) {
      const isVideo = /\/(video|photo)\/\d+/i.test(path) || host === "vm.tiktok.com" || host === "vt.tiktok.com";
      return { knownPlatform: true, detected: isVideo, url: isVideo ? rawUrl : null };
    }

    if (host === "vimeo.com") {
      const isVideo = /^\/\d+/.test(path) || /^\/channels\/[^/]+\/\d+/.test(path);
      return { knownPlatform: true, detected: isVideo, url: isVideo ? rawUrl : null };
    }

    if (host === "globoplay.globo.com") {
      const isVideo = /\/v\/\d+/.test(path);
      return { knownPlatform: true, detected: isVideo, url: isVideo ? rawUrl : null };
    }

    if (host === "twitch.tv" || host === "m.twitch.tv" || host === "clips.twitch.tv") {
      if (host === "clips.twitch.tv") {
        const hasClip = path.length > 1 && !path.startsWith("/embed");
        return { knownPlatform: true, detected: hasClip, url: hasClip ? rawUrl : null };
      }
      const isVodOrClip = /^\/videos\/\d+/.test(path) || /\/clip\/[a-zA-Z0-9_-]+/.test(path);
      if (isVodOrClip) return { knownPlatform: true, detected: true, url: rawUrl };
      // Canal ao vivo: confirma se existe <video> visível
      const hasLiveVideo = hasVisibleVideoElement();
      const isChannel = /^\/[a-zA-Z0-9_]+\/?$/.test(path) && !/^\/(directory|downloads|jobs|p|search|settings|subscriptions|wallet)\b/i.test(path);
      return { knownPlatform: true, detected: isChannel && hasLiveVideo, url: isChannel && hasLiveVideo ? rawUrl : null };
    }

    if (host === "x.com" || host === "twitter.com" || host === "mobile.twitter.com") {
      const isStatus = /\/status\/\d+/.test(path);
      const hasVid = isStatus && hasVisibleVideoElement();
      return { knownPlatform: true, detected: hasVid, url: hasVid ? rawUrl : null };
    }

    if (host === "facebook.com" || host === "fb.watch") {
      const isVid = host === "fb.watch" || /^\/(watch|reel|share\/v|share\/r)\b/i.test(path) || /\/videos\/\d+/i.test(path);
      return { knownPlatform: true, detected: isVid, url: isVid ? rawUrl : null };
    }

    if (host === "dailymotion.com" || host === "dai.ly") {
      const isVid = host === "dai.ly" ? path.length > 1 : /^\/video\/[a-zA-Z0-9]+/i.test(path);
      return { knownPlatform: true, detected: isVid, url: isVid ? rawUrl : null };
    }

    return { knownPlatform: false, detected: false, url: null };
  }

  const AD_TOKEN_RE = /(?:^|[\s_-])(vast|vpaid|ima-ad|ad-video|ad-player|ad-container|ad-overlay|rmp-ad|jw-flag-ads|vjs-ad|preroll|midroll|postroll|adsbygoogle)(?:$|[\s_-])/i;
  const AD_LABEL_RE = /^(?:publicidade|advertisement|anúncio|anuncio|sponsored)$/i;
  const AD_URL_RE = /(?:doubleclick\.net|googlesyndication\.com|imasdk\.googleapis\.com|adnxs\.com|exoclick\.com|adcash\.com|popads\.net|[/?&](?:vast|vpaid)(?:[=/&?]|$))/i;
  const IAB_AD_SIZES = [
    [300, 250], [336, 280], [728, 90], [160, 600], [300, 600],
    [120, 600], [468, 60], [970, 90], [970, 250], [320, 50], [320, 100]
  ];

  function isAdUrl(rawUrl) {
    return Boolean(rawUrl && AD_URL_RE.test(rawUrl));
  }

  function isAdVideoElement(el) {
    let cur = el;
    for (let depth = 0; cur && depth < 7; depth++, cur = cur.parentElement) {
      const id = String(cur.id || "");
      const cls = typeof cur.className === "string" ? cur.className : "";
      if (id.includes("▶__") || cls.includes("▶__")) return true;
      if (AD_TOKEN_RE.test(id) || AD_TOKEN_RE.test(cls)) return true;
      const title = (cur.getAttribute && (cur.getAttribute("title") || cur.getAttribute("aria-label"))) || "";
      if (title && AD_LABEL_RE.test(title.trim())) return true;
    }
    return false;
  }

  function isLikelyAdSubFrame() {
    if (isTopFrame) return false;
    const w = window.innerWidth || 0;
    const h = window.innerHeight || 0;
    if (w > 0 && h > 0) {
      if (w < 320 || h < 180) return true;
      for (const [aw, ah] of IAB_AD_SIZES) {
        if (Math.abs(w - aw) <= 6 && Math.abs(h - ah) <= 6) return true;
      }
    }
    try {
      if (window.frameElement) {
        const title = window.frameElement.getAttribute("title") || window.frameElement.getAttribute("aria-label") || "";
        if (title && AD_LABEL_RE.test(title.trim())) return true;
        if (isAdVideoElement(window.frameElement)) return true;
      }
    } catch {
      // Cross-origin frameElement inacessível
    }
    return false;
  }

  function getResolvedVideoSrc(v) {
    const candidates = [];
    if (v.currentSrc && v.currentSrc.trim()) {
      candidates.push(v.currentSrc.trim());
    }
    const rawAttrSrc = (v.getAttribute("src") || "").trim();
    if (rawAttrSrc) {
      candidates.push(rawAttrSrc);
    }
    const sourceEl = v.querySelector("source[src]");
    if (sourceEl) {
      const rawSourceSrc = (sourceEl.getAttribute("src") || "").trim();
      if (rawSourceSrc) {
        candidates.push(rawSourceSrc);
      }
    }

    for (const raw of candidates) {
      if (/^(?:data|about|javascript):/i.test(raw)) continue;
      if (/^blob:/i.test(raw)) return raw;
      try {
        const resolved = new URL(raw, location.href).href;
        if (resolved === location.href) continue;
        if (/^https?:\/\//i.test(resolved)) return resolved;
      } catch {
        // URL inválida
      }
    }
    return "";
  }

  function findRecentManifestFromPerformance() {
    try {
      const entries = performance.getEntriesByType("resource") || [];
      for (let i = entries.length - 1; i >= 0; i--) {
        const name = entries[i] && entries[i].name;
        if (!name || !/^https?:\/\//i.test(name) || isAdUrl(name)) continue;
        if (/\.(?:m3u8|mpd)(?:$|[?#])/i.test(name)) {
          return name;
        }
      }
    } catch {
      // Ignora restrições da Performance API
    }
    return "";
  }

  function extractCleanPageTitle() {
    let paramTitle = "";
    try {
      paramTitle = (new URL(location.href).searchParams.get("title") || "").trim();
    } catch {
      // Ignora URL inválida
    }
    const metaEl = document.querySelector('meta[property="og:title"], meta[name="twitter:title"]');
    const ogTitle = ((metaEl && metaEl.getAttribute("content")) || "").trim();
    const docTitle = (document.title || "").trim();

    if (paramTitle && docTitle && docTitle.toLowerCase().includes(paramTitle.toLowerCase())) {
      return docTitle;
    }
    if (paramTitle) {
      return paramTitle;
    }
    return ogTitle || docTitle || "";
  }

  function extractPagePoster(v) {
    const candidates = [];
    if (v && v.getAttribute("poster") && v.poster) {
      candidates.push(v.poster);
    }
    try {
      const paramPoster = (new URL(location.href).searchParams.get("poster") || "").trim();
      if (paramPoster) candidates.push(paramPoster);
    } catch {
      // Ignora
    }
    const ogImg = document.querySelector('meta[property="og:image"], meta[name="twitter:image"]');
    if (ogImg && ogImg.getAttribute("content")) {
      candidates.push(ogImg.getAttribute("content").trim());
    }
    for (const raw of candidates) {
      try {
        const resolved = new URL(raw, location.href).href;
        if (/^https?:\/\//i.test(resolved)) return resolved;
      } catch {
        // Ignora
      }
    }
    return "";
  }

  function hasVisibleVideoElement() {
    const videos = document.querySelectorAll("video");
    for (const v of videos) {
      if (isAdVideoElement(v)) continue;
      const rect = v.getBoundingClientRect();
      if (rect.width >= 180 && rect.height >= 100) {
        const src = getResolvedVideoSrc(v);
        if (src && !isAdUrl(src)) return true;
      }
    }
    return false;
  }

  function findEmbeddedOrHtml5Video() {
    // 1. Verifica iframes de players conhecidos (YouTube, Vimeo, Dailymotion, Twitch)
    const iframes = document.querySelectorAll("iframe[src]");
    for (const iframe of iframes) {
      const rect = iframe.getBoundingClientRect();
      if (rect.width < 180 || rect.height < 100) continue;
      const src = iframe.getAttribute("src") || "";
      for (const pattern of EMBED_PATTERNS) {
        const m = src.match(pattern.re);
        if (m) {
          return { detected: true, videoUrl: pattern.toUrl(m) };
        }
      }
    }

    // 2. Verifica se este próprio sub-frame é um embed de vídeo conhecido
    if (!isTopFrame) {
      for (const pattern of EMBED_PATTERNS) {
        const m = location.href.match(pattern.re);
        if (m) {
          return { detected: true, videoUrl: pattern.toUrl(m) };
        }
      }
      if (isLikelyAdSubFrame()) {
        return { detected: false, videoUrl: null };
      }
    }

    // 3. Verifica elementos <video> reais e visíveis na página (ignorando anúncios e priorizando o player principal)
    const videos = document.querySelectorAll("video");
    let bestVideo = null;
    let bestSrc = "";
    let bestScore = -1;

    for (const v of videos) {
      if (isAdVideoElement(v)) continue;
      const rect = v.getBoundingClientRect();
      if (rect.width < 200 || rect.height < 110) continue;

      const style = window.getComputedStyle(v);
      if (style.display === "none" || style.visibility === "hidden" || parseFloat(style.opacity || "1") === 0) {
        continue;
      }

      const directSrc = getResolvedVideoSrc(v);
      if (!directSrc || isAdUrl(directSrc)) continue;

      const area = rect.width * rect.height;
      const playingBonus = (!v.paused && !v.ended && v.readyState >= 2) ? 1000000 : 0;
      const durationBonus = (Number.isFinite(v.duration) && v.duration > 90) ? 300000 : 0;
      const score = area + playingBonus + durationBonus;

      if (score > bestScore) {
        bestScore = score;
        bestVideo = v;
        bestSrc = directSrc;
      }
    }

    if (bestVideo && bestSrc) {
      const isHttpMedia = /^https?:\/\//i.test(bestSrc);
      const directMediaUrl = isHttpMedia ? bestSrc : findRecentManifestFromPerformance();
      const mediaDuration = (Number.isFinite(bestVideo.duration) && bestVideo.duration > 0)
        ? Math.round(bestVideo.duration)
        : 0;
      const mediaPoster = extractPagePoster(bestVideo);

      if (isTopFrame) {
        return {
          detected: true,
          videoUrl: location.href,
          directMediaUrl,
          embedUrl: "",
          refererUrl: location.href,
          mediaPoster,
          mediaDuration
        };
      }

      // Em sub-frame genérico, reporta o iframe como embedUrl e o stream direto como directMediaUrl
      if (directMediaUrl || /^blob:/i.test(bestSrc)) {
        return {
          detected: true,
          videoUrl: "",
          embedUrl: location.href,
          directMediaUrl,
          refererUrl: location.href,
          mediaPoster,
          mediaDuration
        };
      }
    }

    return { detected: false, videoUrl: null };
  }

  function isOxeAnimesMoviePage(rawUrl) {
    try {
      const u = new URL(rawUrl);
      const host = u.hostname.replace(/^www\./i, "").toLowerCase();
      if (host !== "oxeanimes.com.br" || !u.pathname.startsWith("/watch-movie")) return false;
      const type = (u.searchParams.get("type") || "").toLowerCase();
      return !u.searchParams.has("series") && type !== "series" && type !== "serie" && type !== "animes";
    } catch {
      return false;
    }
  }

  function computeTopFrameState() {
    const platform = analyzeUrlPlatform(location.href);
    let detected = false;
    let videoUrl = null;
    let directMediaUrl = "";
    let embedUrl = "";
    let refererUrl = location.href;
    let mediaPoster = "";
    let mediaDuration = 0;

    if (platform.knownPlatform) {
      detected = platform.detected;
      videoUrl = platform.url;
    } else {
      const generic = findEmbeddedOrHtml5Video();
      detected = generic.detected;
      videoUrl = generic.videoUrl;
      directMediaUrl = generic.directMediaUrl || "";
      embedUrl = generic.embedUrl || "";
      refererUrl = generic.refererUrl || location.href;
      mediaPoster = generic.mediaPoster || extractPagePoster(null);
      mediaDuration = generic.mediaDuration || 0;

      // Em filmes do OxeAnimes o ID na URL já é único; em séries aguarda o <video> real começar para capturar o episódio exato
      if (!detected && isOxeAnimesMoviePage(location.href)) {
        detected = true;
        videoUrl = location.href;
      }
    }

    const mediaTitle = platform.knownPlatform ? "" : extractCleanPageTitle();
    return {
      detected,
      videoUrl,
      pageUrl: location.href,
      directMediaUrl,
      embedUrl,
      refererUrl,
      mediaTitle,
      mediaPoster,
      mediaDuration
    };
  }

  function checkAndReport() {
    if (!chrome.runtime?.id) return;

    if (isTopFrame) {
      const state = computeTopFrameState();
      const hasDuration = state.mediaDuration > 0 ? "1" : "0";
      const key = `top|${state.detected}|${state.videoUrl || ""}|${state.directMediaUrl}|${state.mediaTitle}|${hasDuration}|${location.href}`;
      if (key === lastPayloadKey) return;
      lastPayloadKey = key;

      chrome.runtime.sendMessage({
        type: "VIDEO_DETECTION",
        isTopFrame: true,
        ...state
      }).catch(() => {});
    } else {
      // Em sub-frames, apenas reporta quando há vídeo real (nunca sobrescreve positivamente para false)
      const sub = findEmbeddedOrHtml5Video();
      if (!sub.detected || (!sub.videoUrl && !sub.embedUrl && !sub.directMediaUrl)) return;

      const hasDuration = (sub.mediaDuration || 0) > 0 ? "1" : "0";
      const key = `sub|${sub.videoUrl || ""}|${sub.embedUrl || ""}|${sub.directMediaUrl || ""}|${hasDuration}`;
      if (key === lastPayloadKey) return;
      lastPayloadKey = key;

      chrome.runtime.sendMessage({
        type: "VIDEO_DETECTION",
        isTopFrame: false,
        detected: true,
        videoUrl: sub.videoUrl || "",
        embedUrl: sub.embedUrl || "",
        directMediaUrl: sub.directMediaUrl || "",
        refererUrl: sub.refererUrl || location.href,
        mediaPoster: sub.mediaPoster || "",
        mediaDuration: sub.mediaDuration || 0
      }).catch(() => {});
    }
  }

  if (isTopFrame && chrome.runtime?.onMessage) {
    chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
      if (msg && msg.type === "PROBE_VIDEO_NOW") {
        sendResponse(computeTopFrameState());
        return false;
      }
      return false;
    });
  }

  function scheduleCheck(delay = 350) {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(checkAndReport, delay);
  }

  // Checagem inicial e eventos de navegação/carregamento de mídia em SPAs
  checkAndReport();
  setTimeout(checkAndReport, 1200);

  window.addEventListener("yt-navigate-finish", () => scheduleCheck(150));
  window.addEventListener("popstate", () => scheduleCheck(200));
  window.addEventListener("hashchange", () => scheduleCheck(200));
  document.addEventListener("loadedmetadata", () => scheduleCheck(150), true);
  document.addEventListener("loadeddata", () => scheduleCheck(150), true);
  document.addEventListener("durationchange", () => scheduleCheck(200), true);
  document.addEventListener("play", () => scheduleCheck(150), true);

  let lastHref = location.href;
  const observer = new MutationObserver(() => {
    if (location.href !== lastHref) {
      lastHref = location.href;
      lastPayloadKey = "";
      scheduleCheck(200);
    } else {
      scheduleCheck(700);
    }
  });

  if (document.documentElement) {
    observer.observe(document.documentElement, { childList: true, subtree: true });
  }
})();
