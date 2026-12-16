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

  function hasVisibleVideoElement() {
    const videos = document.querySelectorAll("video");
    for (const v of videos) {
      const rect = v.getBoundingClientRect();
      if (rect.width >= 180 && rect.height >= 100) {
        const hasSrc = Boolean(v.currentSrc || v.src || v.querySelector("source[src]") || v.readyState >= 1);
        if (hasSrc) return true;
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
    }

    // 3. Verifica elementos <video> reais e visíveis na página
    const videos = document.querySelectorAll("video");
    for (const v of videos) {
      const rect = v.getBoundingClientRect();
      if (rect.width < 200 || rect.height < 110) continue;

      const directSrc = v.currentSrc || v.src || (v.querySelector("source[src]") && v.querySelector("source[src]").src) || "";
      if (!directSrc && v.readyState < 1) continue;

      // Se o vídeo tem URL direta http(s) (.mp4, .m3u8, .webm), usa caso a página seja genérica;
      // se for blob: (MSE/HLS), envia a URL da página principal para o yt-dlp extrair.
      if (directSrc && /^https?:\/\//i.test(directSrc)) {
        return { detected: true, videoUrl: isTopFrame ? location.href : directSrc, directMediaUrl: directSrc };
      }
      if (isTopFrame) {
        return { detected: true, videoUrl: location.href };
      }
    }

    return { detected: false, videoUrl: null };
  }

  function checkAndReport() {
    if (!chrome.runtime?.id) return;

    if (isTopFrame) {
      const platform = analyzeUrlPlatform(location.href);
      let detected = false;
      let videoUrl = null;

      if (platform.knownPlatform) {
        detected = platform.detected;
        videoUrl = platform.url;
      } else {
        const generic = findEmbeddedOrHtml5Video();
        detected = generic.detected;
        videoUrl = generic.videoUrl;
      }

      const key = `top|${detected}|${videoUrl || ""}|${location.href}`;
      if (key === lastPayloadKey) return;
      lastPayloadKey = key;

      chrome.runtime.sendMessage({
        type: "VIDEO_DETECTION",
        isTopFrame: true,
        detected,
        videoUrl,
        pageUrl: location.href
      }).catch(() => {});
    } else {
      // Em sub-frames, apenas reporta quando há vídeo real (nunca sobrescreve positivamente para false)
      const sub = findEmbeddedOrHtml5Video();
      if (!sub.detected || !sub.videoUrl) return;

      const key = `sub|${sub.videoUrl}`;
      if (key === lastPayloadKey) return;
      lastPayloadKey = key;

      chrome.runtime.sendMessage({
        type: "VIDEO_DETECTION",
        isTopFrame: false,
        detected: true,
        videoUrl: sub.videoUrl
      }).catch(() => {});
    }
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
  document.addEventListener("loadedmetadata", () => scheduleCheck(200), true);
  document.addEventListener("play", () => scheduleCheck(200), true);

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
