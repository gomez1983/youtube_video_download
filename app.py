import os
import re
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog
from flask import Flask, request, jsonify, send_from_directory, make_response

import yt_dlp


def _ensure_silent_stdio():
    """Garante stdout/stderr válidos quando executado via pythonw.exe (sem console)."""
    if sys.stdout is None or sys.stderr is None:
        log_dir = os.path.join(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()), "YTDL")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "backend.log")
        log_file = open(log_path, "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file


_ensure_silent_stdio()

app = Flask(__name__, static_folder=".", static_url_path="")

ALLOWED_ORIGIN_RE = re.compile(
    r"^(?:(?:chrome|edge|moz)-extension://[a-zA-Z0-9_-]+|http://(?:127\.0\.0\.1|localhost)(?::\d+)?)$"
)


@app.before_request
def handle_preflight():
    if request.method == "OPTIONS":
        return make_response("", 204)


@app.after_request
def apply_cors_headers(response):
    origin = request.headers.get("Origin", "")
    if origin and ALLOWED_ORIGIN_RE.match(origin):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"
    else:
        response.headers["Access-Control-Allow-Origin"] = "http://127.0.0.1:5000"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response


def create_temp_cookiefile(cookies_text):
    """Cria arquivo temporário Netscape cookies.txt fora do Google Drive para uso pelo yt-dlp."""
    if not cookies_text or not cookies_text.strip():
        return None
    fd, path = tempfile.mkstemp(prefix="ytdl_cookies_", suffix=".txt")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(cookies_text)
    return path


def remove_temp_file(path):
    if path and os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass

# Estado global de progresso por download_id
progress_data = {}
progress_lock = threading.Lock()


def make_progress_hook(download_id, is_playlist=False):
    def hook(d):
        with progress_lock:
            info = d.get("info_dict", {})
            p_index = info.get("playlist_index")
            p_count = info.get("playlist_count") or info.get("n_entries")
            video_title = info.get("title") or os.path.basename(d.get("filename", ""))

            if d["status"] == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                downloaded = d.get("downloaded_bytes", 0)
                percent = (downloaded / total * 100) if total else 0
                speed = d.get("speed") or 0
                eta = d.get("eta") or 0
                progress_data[download_id] = {
                    "status": "downloading",
                    "percent": round(percent, 1),
                    "speed": round(speed / 1024, 1) if speed else 0,  # KB/s
                    "eta": eta,
                    "filename": d.get("filename", ""),
                    "is_playlist": is_playlist,
                    "playlist_index": p_index,
                    "playlist_count": p_count,
                    "video_title": video_title,
                }
            elif d["status"] == "finished":
                if not is_playlist:
                    # Só uma faixa terminou: ainda podem faltar o áudio, a junção e a conversão.
                    # "finished" só é publicado por run_download, quando o arquivo está pronto.
                    progress_data[download_id] = {
                        "status": "downloading",
                        "percent": 100,
                        "speed": 0,
                        "eta": 0,
                        "filename": d.get("filename", ""),
                        "is_playlist": False,
                        "video_title": video_title,
                    }
                else:
                    progress_data[download_id] = {
                        "status": "item_finished",
                        "percent": 100,
                        "filename": d.get("filename", ""),
                        "is_playlist": True,
                        "playlist_index": p_index,
                        "playlist_count": p_count,
                        "video_title": video_title,
                    }
            elif d["status"] == "error":
                progress_data[download_id] = {
                    "status": "error",
                    "message": str(d.get("error", "Erro desconhecido")),
                }

    return hook


def find_ffmpeg():
    import shutil
    import glob

    # 1. Tenta PATH do sistema primeiro (rápido e universal)
    which_ffmpeg = shutil.which("ffmpeg")
    if which_ffmpeg:
        return which_ffmpeg

    # 2. Busca dinâmica em qualquer versão instalada via winget no usuário atual
    local_appdata = os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local")
    winget_packages = os.path.join(local_appdata, "Microsoft", "WinGet", "Packages")
    for pattern in (
        os.path.join(winget_packages, "Gyan.FFmpeg*", "**", "bin", "ffmpeg.exe"),
        os.path.join(winget_packages, "*FFmpeg*", "**", "ffmpeg.exe"),
    ):
        matches = glob.glob(pattern, recursive=True)
        if matches:
            return matches[0]

    return "ffmpeg"


def find_js_runtimes():
    """Detecta runtimes JS (deno, node, bun, quickjs) para o solver EJS do YouTube."""
    import shutil

    local_appdata = os.environ.get("LOCALAPPDATA", "")
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    candidates = [
        ("deno", ("deno",), (
            os.path.expanduser(r"~\.deno\bin\deno.exe"),
            os.path.join(local_appdata, "Microsoft", "WinGet", "Links", "deno.exe"),
        )),
        ("node", ("node",), (
            os.path.join(program_files, "nodejs", "node.exe"),
            os.path.join(local_appdata, "Programs", "nodejs", "node.exe"),
        )),
        ("bun", ("bun",), (
            os.path.expanduser(r"~\.bun\bin\bun.exe"),
        )),
        ("quickjs", ("qjs", "quickjs"), ()),
    ]

    runtimes = {}
    for runtime_name, bins, extra_paths in candidates:
        found = next((shutil.which(b) for b in bins if shutil.which(b)), None)
        if not found:
            found = next((p for p in extra_paths if p and os.path.isfile(p)), None)
        if found:
            runtimes[runtime_name] = {"path": found}

    return runtimes or {"deno": {"path": None}, "node": {"path": None}}


def yt_ejs_opts():
    """Opções para resolver desafios JS do YouTube (necessário em vídeos autenticados/restritos)."""
    return {
        "js_runtimes": find_js_runtimes(),
        "remote_components": ["ejs:github"],
    }


class PremiereError(Exception):
    """Falha ao gerar o arquivo compatível com o Premiere."""


def _probe_media(path, ffmpeg_bin):
    """Retorna codecs e duração do arquivo via ffprobe, ou None se não for possível analisar."""
    import json
    import shutil
    import subprocess

    probe = os.path.join(os.path.dirname(ffmpeg_bin), "ffprobe.exe")
    if not os.path.isfile(probe):
        probe = shutil.which("ffprobe")
    if not probe:
        return None

    result = subprocess.run(
        [probe, "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode != 0:
        return None
    try:
        data = json.loads(result.stdout)
        streams = data.get("streams", [])
        return {
            "video": next((s for s in streams if s.get("codec_type") == "video"), None),
            "audio": next((s for s in streams if s.get("codec_type") == "audio"), None),
            "duration": float(data.get("format", {}).get("duration") or 0),
        }
    except ValueError:
        return None


def _run_ffmpeg(cmd, duration, on_percent):
    """Executa o ffmpeg informando o percentual. Retorna None se deu certo, ou o texto do erro."""
    import subprocess

    # stderr vai para arquivo: um PIPE não lido travaria o ffmpeg ao encher
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=err,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        for raw in proc.stdout:
            key, _, value = raw.decode("ascii", "ignore").strip().partition("=")
            if key == "out_time_us" and duration and value.isdigit():
                on_percent(min(99.9, round(int(value) / (duration * 10000), 1)))
        if proc.wait() == 0:
            return None
        err.seek(0)
        lines = err.read().decode("utf-8", "replace").strip().splitlines()
        return lines[-1] if lines else f"ffmpeg encerrou com código {proc.returncode}"


def convert_for_premiere(input_path, ffmpeg_bin, on_percent=lambda p: None):
    """Gera <nome>_premiere.mp4 em H.264 + AAC, recodificando apenas o que for necessário."""
    info = _probe_media(input_path, ffmpeg_bin)
    if info and not info["video"]:
        raise PremiereError("o arquivo baixado não tem vídeo")

    video = (info or {}).get("video") or {}
    audio = (info or {}).get("audio") or {}
    copy_video = video.get("codec_name") == "h264" and video.get("pix_fmt") in ("yuv420p", "yuvj420p")
    copy_audio = audio.get("codec_name") == "aac" and audio.get("profile") == "LC"

    base, _ = os.path.splitext(input_path)
    output_path = base + "_premiere.mp4"
    # Nome provisório: o _premiere.mp4 só aparece depois de pronto e conferido
    part_path = base + "_premiere.part.mp4"

    encode_video = ["-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"]
    encode_audio = ["-c:a", "aac", "-b:a", "256k"]
    plans = [(copy_video, copy_audio)]
    if copy_video or copy_audio:
        plans.append((False, False))  # se a cópia direta falhar, recodifica tudo

    error = None
    try:
        for keep_video, keep_audio in plans:
            cmd = [ffmpeg_bin, "-hide_banner", "-nostats", "-loglevel", "error", "-progress", "pipe:1",
                   "-y", "-i", input_path, "-map", "0:v:0", "-map", "0:a:0?"]
            cmd += ["-c:v", "copy"] if keep_video else encode_video
            cmd += ["-c:a", "copy"] if keep_audio else encode_audio
            cmd += ["-movflags", "+faststart", part_path]

            error = _run_ffmpeg(cmd, (info or {}).get("duration"), on_percent)
            if error is None and info:
                result = _probe_media(part_path, ffmpeg_bin) or {}
                if (result.get("video") or {}).get("codec_name") != "h264":
                    error = "o arquivo gerado não está em H.264"
                elif audio and (result.get("audio") or {}).get("codec_name") != "aac":
                    error = "o arquivo gerado não está com áudio AAC"
            if error is None:
                os.replace(part_path, output_path)
                return output_path
    except OSError as exc:
        error = str(exc)
    finally:
        remove_temp_file(part_path)

    raise PremiereError(error)


class YDLLogger:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def debug(self, msg):
        pass

    def warning(self, msg):
        self.warnings.append(msg)

    def error(self, msg):
        clean = re.sub(r"\x1b\[[0-9;]*m", "", str(msg)).strip()
        self.errors.append(clean)


TEMPORARY_LINK_MESSAGE = "Este site usa um link temporário que não pode ser baixado fora do player."
UNSUPPORTED_SITE_MESSAGE = (
    "Este site carrega o vídeo via JavaScript e não é suportado diretamente pelo yt-dlp. "
    "Dê play no vídeo na página e abra a extensão YT/DL na própria aba do player."
)
OXEANIMES_NEED_PLAY_MESSAGE = (
    "Dê play no episódio desejado no player da página antes de abrir a extensão YT/DL "
    "(se já deu play, recarregue a extensão em chrome://extensions/ e pressione F5 na aba)."
)

_EXPIRY_PARAMS = {"expire", "expires", "exp", "x-amz-expires", "x-goog-expires"}
_SIGNATURE_PARAMS = {"sig", "signature", "lsig", "hmac", "x-amz-signature", "x-goog-signature"}
_GENERIC_MEDIA_NAMES = {
    "stream", "video", "watch", "play", "player", "index", "master",
    "playlist", "media", "file", "download", "output", "chunklist", "manifest",
}
_KNOWN_MEDIA_EXTS = {
    "mp4", "mkv", "webm", "mov", "avi", "flv", "ts", "m4v",
    "mp3", "m4a", "ogg", "opus", "wav", "aac", "m3u8", "mpd",
}
_NESTED_URL_PARAMS = {"url", "src", "file", "video", "stream", "media", "source", "target"}


def is_temporary_media_link(url):
    """True para link direto de mídia assinado e com prazo (ex.: googlevideo), válido só na sessão do player."""
    from urllib.parse import parse_qsl, urlsplit

    try:
        parts = urlsplit(url or "")
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    if host == "googlevideo.com" or host.endswith(".googlevideo.com"):
        return True
    params = {k.lower() for k, _ in parse_qsl(parts.query, keep_blank_values=True)}
    return bool(params & _EXPIRY_PARAMS) and bool(params & _SIGNATURE_PARAMS)


def redact_signed_params(text):
    """Oculta assinaturas e IP de links que apareçam em mensagens de erro."""
    return re.sub(
        r"(?i)([?&](?:sig|lsig|signature|hmac|ip|cpn|x-amz-signature|x-amz-credential|x-amz-security-token|x-goog-signature|x-goog-credential)=)[^&\s'\"]+",
        r"\1***",
        text,
    )


def clean_error_message(err_str, url=""):
    clean = re.sub(r"\x1b\[[0-9;]*m", "", str(err_str)).strip()
    # Decide pelo link pedido: um 403 em página comum (YouTube etc.) mantém a mensagem original
    if is_temporary_media_link(url) and re.search(r"HTTP Error (?:401|403|404|410)\b", clean):
        return TEMPORARY_LINK_MESSAGE
    clean = redact_signed_params(clean)
    if "Sign in to confirm your age" in clean:
        return "Vídeo com restrição de idade. Ative 'Usar cookies desta sessão' nas opções avançadas da extensão (estando logado no YouTube) ou importe um arquivo cookies.txt."
    if "Join this channel to get access to members-only content" in clean:
        return "Vídeo exclusivo para membros do canal. Se você for membro, selecione seu navegador em 'Cookies do navegador' ou importe um arquivo cookies.txt."
    if "Unable to extract universal data for rehydration" in clean:
        return "Erro ao extrair vídeo do TikTok. Atualize o pacote yt-dlp (.venv/Scripts/python.exe -m pip install -U yt-dlp curl-cffi) e execute instalar_inicializacao_automatica.bat."
    if OXEANIMES_NEED_PLAY_MESSAGE in clean:
        return OXEANIMES_NEED_PLAY_MESSAGE
    if "Unsupported URL:" in clean or "No suitable extractor" in clean:
        return UNSUPPORTED_SITE_MESSAGE
    return clean


def is_unsupported_url_error(exc):
    msg = re.sub(r"\x1b\[[0-9;]*m", "", str(exc))
    if "Unsupported URL:" in msg or "No suitable extractor" in msg:
        return True
    exc_info = getattr(exc, "exc_info", None)
    if exc_info and len(exc_info) >= 2 and isinstance(exc_info[1], yt_dlp.utils.UnsupportedError):
        return True
    return isinstance(getattr(exc, "__cause__", None), yt_dlp.utils.UnsupportedError)


def infer_media_stem_and_ext(media_url):
    """Extrai nome-base útil e extensão real de links diretos ou proxies (/api/stream?url=...mp4)."""
    from urllib.parse import parse_qsl, unquote, urlsplit

    candidates = [media_url]
    try:
        parts = urlsplit(media_url or "")
        for k, v in parse_qsl(parts.query, keep_blank_values=False):
            decoded = unquote(v) if ("://" not in v and "%2f" in v.lower()) else v
            if k.lower() in _NESTED_URL_PARAMS or "://" in decoded or re.search(r"\.[a-zA-Z0-9]{2,4}(?:$|[?#])", decoded):
                candidates.append(decoded)
    except ValueError:
        pass

    best_stem = ""
    best_ext = ""
    for raw in reversed(candidates):
        try:
            path = unquote(urlsplit(raw).path or "")
        except ValueError:
            continue
        base = os.path.basename(path.rstrip("/"))
        if not base:
            continue
        stem, dot_ext = os.path.splitext(base)
        ext = dot_ext.lstrip(".").lower()
        if ext in _KNOWN_MEDIA_EXTS and not best_ext:
            best_ext = ext
        clean_stem = stem.strip()
        if clean_stem and clean_stem.lower() not in _GENERIC_MEDIA_NAMES and not best_stem:
            best_stem = clean_stem

    return best_stem, best_ext


def unwrap_proxy_media_url(media_url):
    """Se media_url for um proxy do tipo /api/stream?url=http://..., retorna a URL http(s) interna."""
    from urllib.parse import parse_qsl, unquote, urlsplit

    try:
        parts = urlsplit(media_url or "")
        for k, v in parse_qsl(parts.query, keep_blank_values=False):
            if k.lower() in _NESTED_URL_PARAMS:
                decoded = unquote(v) if ("://" not in v and "%2f" in v.lower()) else v
                if re.match(r"^https?://", decoded.strip(), re.I):
                    return decoded.strip()
    except ValueError:
        pass
    return ""


def _log_request_diag(route, url, direct_url="", force_single=None, download_playlist=None):
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(url or "")
        host = (parts.hostname or "").lower()
    except ValueError:
        host = ""
    if "oxeanimes" not in host and not direct_url:
        return
    stem, ext = infer_media_stem_and_ext(direct_url) if direct_url else ("", "")
    flags = []
    if force_single is not None:
        flags.append(f"force_single={bool(force_single)}")
    if download_playlist is not None:
        flags.append(f"playlist={bool(download_playlist)}")
    extra = (" " + " ".join(flags)) if flags else ""
    print(
        f"[YTDL] {route} host={host} has_direct={bool(direct_url)} direct_id={stem or 'none'} ext={ext or 'none'}{extra}",
        flush=True,
    )


class OxeAnimesIE(yt_dlp.extractor.common.InfoExtractor):
    """Extrator dedicado para filmes, séries e animes do oxeanimes.com.br (/watch-movie)."""

    IE_NAME = "OxeAnimes"
    _VALID_URL = r"https?://(?:www\.)?oxeanimes\.com\.br/watch-movie\?(?:.+)"

    def __init__(self, downloader=None, hint_direct_url="", hint_duration=0):
        super().__init__(downloader)
        self.hint_direct_url = (hint_direct_url or "").strip()
        try:
            self.hint_duration = max(0, int(float(hint_duration or 0)))
        except (TypeError, ValueError):
            self.hint_duration = 0

    def _real_extract(self, url):
        from urllib.parse import parse_qs, urlsplit
        from yt_dlp.networking.impersonate import ImpersonateTarget

        chrome_imp = ImpersonateTarget(client="chrome")
        parts = urlsplit(url)
        q = parse_qs(parts.query)
        item_id = ((q.get("id") or [""])[0]).strip()
        series_id = ((q.get("series") or [""])[0]).strip()
        item_type = ((q.get("type") or [""])[0]).strip().lower()
        query_title = ((q.get("title") or [""])[0]).strip()
        query_poster = ((q.get("poster") or [""])[0]).strip()
        req_season = ((q.get("season") or q.get("s") or [""])[0]).strip()
        req_episode = ((q.get("episode") or q.get("ep") or q.get("e") or [""])[0]).strip()

        base_origin = f"{parts.scheme or 'https'}://{parts.netloc or 'oxeanimes.com.br'}"
        api_headers = {
            "Referer": url,
            "Origin": base_origin,
            "Accept": "application/json, text/plain, */*",
        }
        catalog_title = query_title
        catalog_poster = query_poster
        noplaylist = bool(self._downloader and self._downloader.params.get("noplaylist"))
        hint_inner = unwrap_proxy_media_url(self.hint_direct_url) or self.hint_direct_url
        has_valid_hint = bool(hint_inner and re.match(r"^https?://", hint_inner, re.I))

        if item_id and (not series_id or item_type not in ("series", "serie")):
            vod_type = item_type or "movie"
            vod_data = self._download_json(
                f"{base_origin}/api/vod?type={vod_type}&info={item_id}",
                item_id or "vod",
                headers=api_headers,
                impersonate=chrome_imp,
                fatal=not bool(series_id or has_valid_hint),
            ) or {}
            item = vod_data.get("item") or {}
            catalog_title = (item.get("title") or catalog_title or "").strip()
            catalog_poster = (item.get("logo") or catalog_poster or "").strip()
            item_url = (item.get("url") or "").strip()

            if re.match(r"^https?://", item_url, re.I):
                ext = infer_media_stem_and_ext(item_url)[1] or "mp4"
                result = {
                    "id": str(item.get("id") or item_id or "movie"),
                    "title": catalog_title or f"OxeAnimes {item_id}",
                    "url": item_url,
                    "ext": ext if ext not in ("m3u8", "mpd") else "mp4",
                    "thumbnail": catalog_poster,
                    "impersonate": chrome_imp,
                }
                if self.hint_duration:
                    result["duration"] = self.hint_duration
                return result

            if not series_id:
                if item.get("series_id"):
                    series_id = str(item["series_id"]).strip()
                elif item_url.startswith("series:"):
                    series_id = item_url.split(":", 1)[1].strip()

        if not series_id and has_valid_hint:
            hint_stem, hint_ext = infer_media_stem_and_ext(self.hint_direct_url)
            ext = hint_ext or "mp4"
            result = {
                "id": hint_stem or item_id or "video",
                "title": catalog_title or hint_stem or "OxeAnimes",
                "url": hint_inner,
                "ext": ext if ext not in ("m3u8", "mpd") else "mp4",
                "thumbnail": catalog_poster,
                "impersonate": chrome_imp,
            }
            if self.hint_duration:
                result["duration"] = self.hint_duration
            return result

        if not series_id:
            raise yt_dlp.utils.ExtractorError("Não foi possível identificar o ID do vídeo ou série no OxeAnimes.", expected=True)

        if not catalog_title and item_id:
            vod_data = self._download_json(
                f"{base_origin}/api/vod?type=series&info={item_id}",
                item_id,
                headers=api_headers,
                impersonate=chrome_imp,
                fatal=False,
            ) or {}
            item = vod_data.get("item") or {}
            catalog_title = (item.get("title") or "").strip()
            catalog_poster = (item.get("logo") or catalog_poster or "").strip()

        series_title = catalog_title or f"Serie {series_id}"
        series_data = self._download_json(
            f"{base_origin}/api/vod/series?id={series_id}",
            series_id,
            headers=api_headers,
            impersonate=chrome_imp,
            fatal=not bool(noplaylist and has_valid_hint),
        ) or {}

        all_episodes = []
        for s_obj in (series_data.get("seasons") or []):
            s_num = s_obj.get("season") or 1
            for ep in (s_obj.get("episodes") or []):
                ep_url = (ep.get("url") or "").strip()
                if not re.match(r"^https?://", ep_url, re.I):
                    continue
                ep_id = str(ep.get("id") or "").strip()
                ep_num = ep.get("num") or 1
                ep_raw_title = (ep.get("title") or "").strip()

                if str(s_num).isdigit() and str(ep_num).isdigit():
                    code = f"S{int(s_num):02d}E{int(ep_num):02d}"
                else:
                    code = f"S{s_num}E{ep_num}"

                if ep_raw_title and not re.match(r"^epis[oó]dio\s*\d+$", ep_raw_title, re.I):
                    full_title = f"{series_title} - {code} - {ep_raw_title}"
                else:
                    full_title = f"{series_title} - {code}"

                ep_ext = infer_media_stem_and_ext(ep_url)[1] or "mp4"
                all_episodes.append({
                    "id": ep_id or f"{series_id}_{s_num}_{ep_num}",
                    "title": full_title,
                    "url": ep_url,
                    "ext": ep_ext if ep_ext not in ("m3u8", "mpd") else "mp4",
                    "thumbnail": (ep.get("image") or catalog_poster or "").strip(),
                    "season_number": int(s_num) if str(s_num).isdigit() else None,
                    "episode_number": int(ep_num) if str(ep_num).isdigit() else None,
                    "impersonate": chrome_imp,
                })

        if not all_episodes and noplaylist and has_valid_hint:
            hint_stem, hint_ext = infer_media_stem_and_ext(self.hint_direct_url)
            ext = hint_ext or "mp4"
            result = {
                "id": hint_stem or str(series_id),
                "title": f"{series_title} - {hint_stem}" if hint_stem else series_title,
                "url": hint_inner,
                "ext": ext if ext not in ("m3u8", "mpd") else "mp4",
                "thumbnail": catalog_poster,
                "impersonate": chrome_imp,
            }
            if self.hint_duration:
                result["duration"] = self.hint_duration
            return result

        if not all_episodes:
            raise yt_dlp.utils.ExtractorError("Nenhum episódio disponível encontrado para esta série.", expected=True)

        if not noplaylist:
            return self.playlist_result(all_episodes, playlist_id=str(series_id), playlist_title=series_title)

        selected = None
        if self.hint_direct_url:
            hint_stem, hint_ext = infer_media_stem_and_ext(self.hint_direct_url)
            for entry in all_episodes:
                entry_stem, _ = infer_media_stem_and_ext(entry["url"])
                if (
                    entry["url"] == hint_inner
                    or (hint_stem and (entry["id"] == hint_stem or entry_stem == hint_stem))
                ):
                    selected = dict(entry)
                    break
            if not selected and has_valid_hint:
                ext = hint_ext or "mp4"
                selected = {
                    "id": hint_stem or str(series_id),
                    "title": f"{series_title} - {hint_stem}" if hint_stem else series_title,
                    "url": hint_inner,
                    "ext": ext if ext not in ("m3u8", "mpd") else "mp4",
                    "thumbnail": catalog_poster,
                    "impersonate": chrome_imp,
                }

        if not selected and (req_season.isdigit() or req_episode.isdigit()):
            target_s = int(req_season) if req_season.isdigit() else 1
            target_e = int(req_episode) if req_episode.isdigit() else 1
            for entry in all_episodes:
                if entry.get("season_number") == target_s and entry.get("episode_number") == target_e:
                    selected = dict(entry)
                    break

        if not selected:
            raise yt_dlp.utils.ExtractorError(OXEANIMES_NEED_PLAY_MESSAGE, expected=True)

        if self.hint_duration:
            selected["duration"] = self.hint_duration
        return selected


def enable_http_429_retry(ydl, max_retries=5, on_retry=None):
    """Aguarda Retry-After e retenta automaticamente quando CDNs/R2 retornam HTTP 429 (ex.: R2_BUSY)."""
    import time
    from yt_dlp.networking.exceptions import HTTPError

    orig_urlopen = ydl.urlopen

    def urlopen_with_429_retry(req):
        for attempt in range(max_retries + 1):
            try:
                return orig_urlopen(req)
            except HTTPError as err:
                if err.status != 429 or attempt >= max_retries:
                    raise
                hdr = ""
                if getattr(err, "response", None) is not None and getattr(err.response, "headers", None):
                    hdr = str(err.response.headers.get("Retry-After") or "").strip()
                wait_s = int(hdr) if hdr.isdigit() else min(5 * (attempt + 1), 20)
                wait_s = max(2, min(wait_s + 1, 30))
                try:
                    err.response.close()
                except Exception:
                    pass
                if on_retry:
                    on_retry(attempt + 1, max_retries, wait_s)
                time.sleep(wait_s)

    ydl.urlopen = urlopen_with_429_retry


def configure_ydl_instance(ydl, direct_url="", page_duration=0, retry_429=False, on_retry=None):
    oxe_ie = OxeAnimesIE(ydl, hint_direct_url=direct_url, hint_duration=page_duration)
    ie_key = oxe_ie.ie_key()
    ydl._ies = {ie_key: oxe_ie, **ydl._ies}
    ydl._ies_instances[ie_key] = oxe_ie
    if retry_429:
        enable_http_429_retry(ydl, on_retry=on_retry)


def build_fallback_metadata(media_url, page_url="", page_title="", page_thumbnail="", page_duration=0):
    from urllib.parse import parse_qs, urlsplit

    query_title = ""
    query_poster = ""
    try:
        q = parse_qs(urlsplit(page_url or "").query)
        query_title = (q.get("title") or [""])[0].strip()
        query_poster = (q.get("poster") or [""])[0].strip()
    except ValueError:
        pass

    raw_title = (page_title or "").strip()
    if query_title and (not raw_title or query_title.lower() not in raw_title.lower()):
        base_title = query_title
    else:
        base_title = raw_title or query_title

    base_title = re.sub(r"[\r\n\t]+", " ", base_title).strip()
    stem, ext = infer_media_stem_and_ext(media_url)

    if base_title and stem and len(stem) <= 24 and stem.lower() not in base_title.lower():
        resolved_title = f"{base_title} - {stem}"
    elif base_title:
        resolved_title = base_title
    else:
        resolved_title = stem

    thumb = (page_thumbnail or "").strip() or query_poster
    if thumb and not re.match(r"^https?://", thumb, re.I):
        thumb = ""

    try:
        dur = int(float(page_duration or 0))
    except (TypeError, ValueError):
        dur = 0

    return {
        "title": resolved_title,
        "ext": ext if ext not in ("m3u8", "mpd") else "",
        "thumbnail": thumb,
        "duration": dur if dur > 0 else 0,
    }


class FallbackMetadataPP(yt_dlp.postprocessor.common.PostProcessor):
    """Completa título, extensão, miniatura e duração em streams diretos via GenericIE."""

    def __init__(self, downloader=None, meta=None):
        super().__init__(downloader)
        self.meta = meta or {}

    def run(self, info):
        if (info.get("extractor") or "").lower() != "generic":
            return [], info

        cur_title = (info.get("title") or "").strip()
        fb_title = self.meta.get("title") or ""
        if fb_title and (not cur_title or cur_title.lower() in _GENERIC_MEDIA_NAMES or cur_title.isdigit()):
            info["title"] = fb_title

        fb_ext = self.meta.get("ext") or ""
        if fb_ext:
            if info.get("ext") in (None, "", "unknown_video", "bin"):
                info["ext"] = fb_ext
            for fmt in (info.get("formats") or []):
                if fmt.get("ext") in (None, "", "unknown_video", "bin"):
                    fmt["ext"] = fb_ext

        if not info.get("thumbnail") and self.meta.get("thumbnail"):
            info["thumbnail"] = self.meta["thumbnail"]

        if not info.get("duration") and self.meta.get("duration"):
            info["duration"] = self.meta["duration"]

        return [], info


def probe_direct_filesize(ydl, info):
    """Obtém o tamanho via Range: bytes=0-0 em streams HTTP diretos quando o GenericIE não informa."""
    from yt_dlp.networking import Request

    requested = info.get("requested_formats") or [info]
    target = requested[0] if requested else info
    media_url = target.get("url") or info.get("url")
    if not media_url or not re.match(r"^https?://", media_url, re.I):
        return 0

    headers = dict(info.get("http_headers") or {})
    headers.update(target.get("http_headers") or {})
    headers["Accept-Encoding"] = "identity"
    headers["Range"] = "bytes=0-0"

    try:
        resp = ydl.urlopen(Request(media_url, headers=headers))
        try:
            cr = resp.headers.get("Content-Range") or ""
            m = re.search(r"/(\d+)\s*$", cr)
            if m:
                return int(m.group(1))
            if getattr(resp, "status", None) == 200:
                cl = resp.headers.get("Content-Length") or ""
                if cl.isdigit():
                    return int(cl)
        finally:
            resp.close()
    except Exception:
        pass
    return 0


def extract_with_fallback(
    base_opts,
    url,
    download,
    embed_url="",
    direct_url="",
    referer_url="",
    page_title="",
    page_thumbnail="",
    page_duration=0,
    prepare_path=False,
    on_retry=None,
):
    """
    Tenta extrair/baixar pela URL principal; se o site não for suportado pelo yt-dlp (Unsupported URL),
    faz fallback automático para o iframe do player (embed_url) ou stream direto do <video> (direct_url).
    """
    primary_meta = build_fallback_metadata(
        url,
        page_url=referer_url or url,
        page_title=page_title,
        page_thumbnail=page_thumbnail,
        page_duration=page_duration,
    )
    try:
        with yt_dlp.YoutubeDL(base_opts) as ydl:
            configure_ydl_instance(
                ydl,
                direct_url=direct_url,
                page_duration=page_duration,
                retry_429=download,
                on_retry=on_retry,
            )
            ydl.add_post_processor(FallbackMetadataPP(ydl, primary_meta), when="pre_process")
            info = ydl.extract_info(url, download=download)
            filename = ydl.prepare_filename(info) if (prepare_path and info) else ""
            direct_bytes = (
                probe_direct_filesize(ydl, info)
                if (not download and info and info.get("direct") and (info.get("extractor") or "").lower() == "generic")
                else 0
            )
            return info, base_opts.get("logger"), filename, direct_bytes, url
    except Exception as primary_exc:
        if not is_unsupported_url_error(primary_exc):
            raise

        unwrapped_direct = unwrap_proxy_media_url(direct_url)
        candidates = []
        for cand, is_direct in ((embed_url, False), (unwrapped_direct, True), (direct_url, True)):
            cand = (cand or "").strip()
            if cand and cand != url and re.match(r"^https?://", cand, re.I):
                if not any(c == cand for c, _ in candidates):
                    candidates.append((cand, is_direct))

        if not candidates:
            raise

        effective_referer = (referer_url or url or "").strip()
        last_exc = primary_exc

        for idx, (cand_url, is_direct) in enumerate(candidates):
            fb_logger = YDLLogger()
            fb_opts = dict(base_opts)
            fb_opts["logger"] = fb_logger
            fb_opts["noplaylist"] = True
            fb_ext_args = dict(fb_opts.get("extractor_args") or {})
            fb_ext_args["generic"] = {"impersonate": ["chrome"]}
            fb_opts["extractor_args"] = fb_ext_args

            headers = dict(fb_opts.get("http_headers") or {})
            if effective_referer and re.match(r"^https?://", effective_referer, re.I):
                headers["Referer"] = effective_referer
            if headers:
                fb_opts["http_headers"] = headers

            meta = build_fallback_metadata(
                cand_url,
                page_url=url,
                page_title=page_title,
                page_thumbnail=page_thumbnail,
                page_duration=page_duration,
            )

            try:
                with yt_dlp.YoutubeDL(fb_opts) as ydl_fb:
                    configure_ydl_instance(
                        ydl_fb,
                        direct_url=direct_url,
                        page_duration=page_duration,
                        retry_429=download,
                        on_retry=on_retry,
                    )
                    ydl_fb.add_post_processor(FallbackMetadataPP(ydl_fb, meta), when="pre_process")
                    info = ydl_fb.extract_info(cand_url, download=download)
                    filename = ydl_fb.prepare_filename(info) if (prepare_path and info) else ""
                    direct_bytes = (
                        probe_direct_filesize(ydl_fb, info)
                        if (not download and info and info.get("direct") and not unwrapped_direct)
                        else 0
                    )
                    return info, fb_logger, filename, direct_bytes, cand_url
            except Exception as fb_exc:
                last_exc = fb_exc
                if idx + 1 < len(candidates):
                    continue
                raise

        raise last_exc


def run_download(
    download_id,
    url,
    output_dir,
    fmt,
    audio_only,
    container,
    browser_cookies,
    cookies_file,
    h264_compat,
    download_playlist=False,
    create_subfolder=True,
    cookies_text="",
    direct_url="",
    embed_url="",
    referer_url="",
    page_title="",
    page_thumbnail="",
    page_duration=0,
):
    with progress_lock:
        progress_data[download_id] = {
            "download_id": download_id,
            "url": url,
            "status": "starting",
            "percent": 0,
            "is_playlist": download_playlist,
        }

    if download_playlist:
        if create_subfolder:
            outtmpl = os.path.join(output_dir, "%(playlist_title,playlist)s", "%(playlist_index)02d - %(title)s.%(ext)s")
        else:
            outtmpl = os.path.join(output_dir, "%(playlist_index)02d - %(title)s.%(ext)s")
    else:
        outtmpl = os.path.join(output_dir, "%(title)s.%(ext)s")

    ydl_logger = YDLLogger()
    premiere_mode = bool(h264_compat and not audio_only)
    premiere_files = []
    premiere_errors = []

    ydl_opts = {
        "outtmpl": outtmpl,
        "progress_hooks": [make_progress_hook(download_id, is_playlist=download_playlist)],
        "quiet": True,
        "no_warnings": True,
        "ffmpeg_location": os.path.dirname(find_ffmpeg()),
        "noplaylist": not download_playlist,
        "no_color": True,
        "ignoreerrors": True if download_playlist else False,
        "logger": ydl_logger,
        **yt_ejs_opts(),
    }

    temp_cookie_path = None
    effective_url = url
    try:
        # Prioridade: cookies_file manual > cookies_text (sessão da extensão) > browser_cookies
        if cookies_file and os.path.isfile(cookies_file):
            ydl_opts["cookiefile"] = cookies_file
        elif cookies_text:
            temp_cookie_path = create_temp_cookiefile(cookies_text)
            if temp_cookie_path:
                ydl_opts["cookiefile"] = temp_cookie_path
        elif browser_cookies:
            ydl_opts["cookiesfrombrowser"] = (browser_cookies,)

        if audio_only:
            ydl_opts["format"] = "bestaudio/best"
            ydl_opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ]
        else:
            if fmt == "best":
                ydl_opts["format"] = "bestvideo+bestaudio/best"
            else:
                ydl_opts["format"] = fmt

            if premiere_mode:
                # Mantém a resolução escolhida e, dentro dela, prefere SDR e H.264 + AAC (evita recodificar)
                ydl_opts["format_sort"] = ["res", "+hdr", "fps", "vcodec:h264", "acodec:aac"]
            else:
                # container define o formato do arquivo final (mp4, mkv, webm, original)
                if container != "original":
                    ydl_opts["merge_output_format"] = container

        if premiere_mode:
            ffmpeg_bin = find_ffmpeg()

            def set_conversion_percent(percent):
                with progress_lock:
                    progress_data[download_id].update(status="remuxing", percent=percent)

            def premiere_hook(filename):
                set_conversion_percent(0)
                try:
                    premiere_files.append(convert_for_premiere(filename, ffmpeg_bin, set_conversion_percent))
                except PremiereError as exc:
                    premiere_errors.append(f"{os.path.basename(filename)}: {exc}")

            ydl_opts["post_hooks"] = [premiere_hook]

        def on_http_retry(attempt, max_retries, wait_s):
            with progress_lock:
                progress_data[download_id] = {
                    "download_id": download_id,
                    "url": url,
                    "status": "retrying",
                    "percent": 0,
                    "is_playlist": download_playlist,
                    "retry_attempt": attempt,
                    "retry_max": max_retries,
                    "retry_wait": wait_s,
                    "message": f"Servidor ocupado (429), tentando novamente em {wait_s}s... ({attempt}/{max_retries})",
                }

        info, active_logger, prepared_filename, _, effective_url = extract_with_fallback(
            ydl_opts,
            url,
            download=True,
            embed_url=embed_url,
            direct_url=direct_url,
            referer_url=referer_url,
            page_title=page_title,
            page_thumbnail=page_thumbnail,
            page_duration=page_duration,
            prepare_path=not download_playlist,
            on_retry=on_http_retry,
        )

        if premiere_errors and not download_playlist:
            raise PremiereError(f"O vídeo foi baixado, mas a conversão para o Premiere falhou: {premiere_errors[0]}")

        with progress_lock:
            if download_playlist:
                skipped_count = len((active_logger or ydl_logger).errors)
                if skipped_count > 0:
                    msg = f"Download da playlist concluído! ({skipped_count} vídeo(s) exclusivo(s) para membros ou indisponíveis foram pulados)."
                else:
                    msg = "Download da playlist concluído com sucesso!"
                if premiere_errors:
                    msg += f" Atenção: {len(premiere_errors)} vídeo(s) não puderam ser convertidos para o Premiere."
            else:
                msg = "Download concluído!"

            progress_data[download_id] = {
                "download_id": download_id,
                "url": url,
                "status": "finished",
                "percent": 100,
                "is_playlist": download_playlist,
                "filename": (premiere_files[-1] if premiere_files else prepared_filename) if (not download_playlist and info) else "",
                "video_title": info.get("title", "") if info else "",
                "message": msg,
            }
    except Exception as e:
        with progress_lock:
            progress_data[download_id] = {
                "download_id": download_id,
                "url": url,
                "status": "error",
                "message": clean_error_message(str(e), direct_url or effective_url or url),
            }
    finally:
        remove_temp_file(temp_cookie_path)


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "default_output_dir": os.path.normpath(os.path.expanduser("~/Downloads")),
    })


@app.route("/browse-file", methods=["POST"])
def browse_file():
    root = tk.Tk()
    root.withdraw()
    root.wm_attributes("-topmost", True)
    file = filedialog.askopenfilename(
        parent=root,
        title="Selecionar arquivo cookies.txt",
        filetypes=[("Arquivo de cookies", "*.txt"), ("Todos os arquivos", "*.*")]
    )
    root.destroy()

    if file:
        file = os.path.normpath(file)
        return jsonify({"file": file})
    return jsonify({"file": None})


@app.route("/browse-folder", methods=["POST"])
def browse_folder():
    # Abre a janela de seleção de pasta nativa do Windows via tkinter
    root = tk.Tk()
    root.withdraw()          # Oculta a janela principal do tkinter
    root.wm_attributes("-topmost", True)  # Garante que o diálogo fica na frente
    folder = filedialog.askdirectory(parent=root, title="Selecionar pasta de destino")
    root.destroy()

    if folder:
        # Converte separadores para o padrão do Windows
        folder = os.path.normpath(folder)
        return jsonify({"folder": folder})
    return jsonify({"folder": None})


@app.route("/info", methods=["POST"])
def get_info():
    data = request.get_json() or {}
    url = data.get("url", "").strip()
    fmt = data.get("format", "best")
    audio_only = data.get("audio_only", False)
    browser_cookies = data.get("browser_cookies", "").strip()
    cookies_file = data.get("cookies_file", "").strip()
    cookies_text = data.get("cookies_text", "")
    force_single = data.get("force_single", False)
    direct_url = data.get("direct_url", "").strip()
    embed_url = data.get("embed_url", "").strip()
    referer_url = data.get("referer_url", "").strip()
    page_title = data.get("page_title", "").strip()
    page_thumbnail = data.get("page_thumbnail", "").strip()
    page_duration = data.get("page_duration", 0)

    if not url:
        return jsonify({"error": "URL não informada"}), 400

    _log_request_diag("/info", url, direct_url=direct_url, force_single=force_single)

    temp_cookie_path = None
    effective_url = url
    try:
        if not (cookies_file and os.path.isfile(cookies_file)) and cookies_text:
            temp_cookie_path = create_temp_cookiefile(cookies_text)

        def apply_cookies(opts):
            if cookies_file and os.path.isfile(cookies_file):
                opts["cookiefile"] = cookies_file
            elif temp_cookie_path:
                opts["cookiefile"] = temp_cookie_path
            elif browser_cookies:
                opts["cookiesfrombrowser"] = (browser_cookies,)

        # 1. Detecção rápida de playlist quando aplicável (não inclui oxeanimes: lá o foco é o episódio em reprodução na aba)
        is_playlist_candidate = ("list=" in url or "/playlist" in url)
        if is_playlist_candidate and not force_single:
            ydl_opts_flat = {
                "extract_flat": True,
                "quiet": True,
                "no_warnings": True,
                "skip_download": True,
                "ffmpeg_location": os.path.dirname(find_ffmpeg()),
                "logger": YDLLogger(),
                **yt_ejs_opts(),
            }
            apply_cookies(ydl_opts_flat)

            try:
                with yt_dlp.YoutubeDL(ydl_opts_flat) as ydl:
                    configure_ydl_instance(ydl, direct_url=direct_url, page_duration=page_duration, retry_429=False)
                    info = ydl.extract_info(url, download=False)
                    if info.get("_type") == "playlist" or info.get("entries"):
                        entries = list(info.get("entries") or [])
                        playlist_count = info.get("playlist_count") or len(entries)
                        has_single_video = bool(re.search(r"(?:[?&]v=|youtu\.be/|/shorts/)([a-zA-Z0-9_-]{11})", url))

                        thumbnail = ""
                        if entries and entries[0]:
                            first = entries[0]
                            thumbnail = first.get("thumbnail") or (first.get("thumbnails") and first.get("thumbnails")[0].get("url")) or ""
                        if not thumbnail and info.get("thumbnails"):
                            thumbnail = info.get("thumbnails")[0].get("url")

                        return jsonify({
                            "is_playlist": True,
                            "has_single_video": has_single_video,
                            "title": info.get("title") or "Playlist",
                            "video_title": entries[0].get("title", "") if has_single_video and entries else "",
                            "playlist_count": playlist_count,
                            "thumbnail": thumbnail,
                            "playlist_id": info.get("id", ""),
                            "duration": None,
                            "filesize": None,
                        })
            except Exception:
                # Fallback para consulta padrão se a extração flat falhar
                pass

        # 2. Consulta padrão de vídeo único
        if audio_only:
            ydl_fmt = "bestaudio/best"
        else:
            ydl_fmt = "bestvideo+bestaudio/best" if fmt == "best" else fmt

        ydl_opts = {
            "format": ydl_fmt,
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "ffmpeg_location": os.path.dirname(find_ffmpeg()),
            "noplaylist": True,
            "logger": YDLLogger(),
            **yt_ejs_opts(),
        }
        apply_cookies(ydl_opts)

        info, _, _, probed_bytes, effective_url = extract_with_fallback(
            ydl_opts,
            url,
            download=False,
            embed_url=embed_url,
            direct_url=direct_url,
            referer_url=referer_url,
            page_title=page_title,
            page_thumbnail=page_thumbnail,
            page_duration=page_duration,
        )
        title = info.get("title", "")
        duration = info.get("duration", 0)

        # Soma o tamanho de todos os formatos selecionados
        requested = info.get("requested_formats") or [info]
        total_bytes = 0
        approximate = False
        for f in requested:
            b = f.get("filesize") or f.get("filesize_approx")
            if b:
                total_bytes += b
                if not f.get("filesize"):
                    approximate = True

        if not total_bytes and probed_bytes:
            total_bytes = probed_bytes

        return jsonify({
            "is_playlist": False,
            "title": title,
            "duration": duration,
            "filesize": total_bytes,
            "approximate": approximate,
            "thumbnail": info.get("thumbnail", ""),
        })
    except Exception as e:
        message = clean_error_message(str(e), direct_url or effective_url or url)
        return jsonify({
            "error": message,
            "temporary_link": message == TEMPORARY_LINK_MESSAGE,
            "unsupported_url": message == UNSUPPORTED_SITE_MESSAGE,
            "need_play": message == OXEANIMES_NEED_PLAY_MESSAGE,
        }), 400
    finally:
        remove_temp_file(temp_cookie_path)


@app.route("/")
def index():
    return send_from_directory(".", "index.html")


@app.route("/download", methods=["POST"])
def start_download():
    data = request.get_json() or {}
    url = data.get("url", "").strip()
    output_dir = data.get("output_dir", "").strip() or os.path.expanduser("~/Downloads")
    fmt = data.get("format", "best")
    audio_only = data.get("audio_only", False)
    container = data.get("container", "mp4")
    browser_cookies = data.get("browser_cookies", "").strip()
    cookies_file = data.get("cookies_file", "").strip()
    cookies_text = data.get("cookies_text", "")
    h264_compat = data.get("h264_compat", False)
    download_playlist = data.get("download_playlist", False)
    create_subfolder = data.get("create_subfolder", True)
    direct_url = data.get("direct_url", "").strip()
    embed_url = data.get("embed_url", "").strip()
    referer_url = data.get("referer_url", "").strip()
    page_title = data.get("page_title", "").strip()
    page_thumbnail = data.get("page_thumbnail", "").strip()
    page_duration = data.get("page_duration", 0)

    if not url:
        return jsonify({"error": "URL não informada"}), 400

    _log_request_diag("/download", url, direct_url=direct_url, download_playlist=download_playlist)

    if not os.path.isdir(output_dir):
        try:
            os.makedirs(output_dir, exist_ok=True)
        except Exception as e:
            return jsonify({"error": f"Diretório inválido: {e}"}), 400

    import uuid
    download_id = str(uuid.uuid4())

    thread = threading.Thread(
        target=run_download,
        args=(
            download_id,
            url,
            output_dir,
            fmt,
            audio_only,
            container,
            browser_cookies,
            cookies_file,
            h264_compat,
            download_playlist,
            create_subfolder,
            cookies_text,
            direct_url,
            embed_url,
            referer_url,
            page_title,
            page_thumbnail,
            page_duration,
        ),
        daemon=True,
    )
    thread.start()

    return jsonify({"download_id": download_id})


@app.route("/progress/<download_id>")
def get_progress(download_id):
    with progress_lock:
        data = progress_data.get(download_id, {"status": "not_found"})
    return jsonify(data)


@app.route("/downloads/active")
def get_active_downloads():
    active_statuses = {"starting", "downloading", "item_finished", "remuxing", "retrying"}
    with progress_lock:
        active = [
            {"download_id": did, **info}
            for did, info in progress_data.items()
            if info.get("status") in active_statuses
        ]
    return jsonify({"active": active})


def _is_port_in_use(host="127.0.0.1", port=5000):
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


if __name__ == "__main__":
    if _is_port_in_use("127.0.0.1", 5000):
        print("Backend YT/DL já está em execução em http://127.0.0.1:5000")
        sys.exit(0)
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)