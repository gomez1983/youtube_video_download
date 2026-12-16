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

_EXPIRY_PARAMS = {"expire", "expires", "exp", "x-amz-expires", "x-goog-expires"}
_SIGNATURE_PARAMS = {"sig", "signature", "lsig", "hmac", "x-amz-signature", "x-goog-signature"}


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
    return clean


def run_download(download_id, url, output_dir, fmt, audio_only, container, browser_cookies, cookies_file, h264_compat, download_playlist=False, create_subfolder=True, cookies_text=""):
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

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)

            if premiere_errors and not download_playlist:
                raise PremiereError(f"O vídeo foi baixado, mas a conversão para o Premiere falhou: {premiere_errors[0]}")

            with progress_lock:
                if download_playlist:
                    skipped_count = len(ydl_logger.errors)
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
                    "filename": (premiere_files[-1] if premiere_files else ydl.prepare_filename(info)) if (not download_playlist and info) else "",
                    "video_title": info.get("title", "") if info else "",
                    "message": msg,
                }
    except Exception as e:
        with progress_lock:
            progress_data[download_id] = {
                "download_id": download_id,
                "url": url,
                "status": "error",
                "message": clean_error_message(str(e), url),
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

    if not url:
        return jsonify({"error": "URL não informada"}), 400

    temp_cookie_path = None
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

        # 1. Detecção rápida de playlist quando aplicável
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

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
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

            return jsonify({
                "is_playlist": False,
                "title": title,
                "duration": duration,
                "filesize": total_bytes,
                "approximate": approximate,
                "thumbnail": info.get("thumbnail", ""),
            })
    except Exception as e:
        message = clean_error_message(str(e), url)
        return jsonify({"error": message, "temporary_link": message == TEMPORARY_LINK_MESSAGE}), 400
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

    if not url:
        return jsonify({"error": "URL não informada"}), 400

    if not os.path.isdir(output_dir):
        try:
            os.makedirs(output_dir, exist_ok=True)
        except Exception as e:
            return jsonify({"error": f"Diretório inválido: {e}"}), 400

    import uuid
    download_id = str(uuid.uuid4())

    thread = threading.Thread(
        target=run_download,
        args=(download_id, url, output_dir, fmt, audio_only, container, browser_cookies, cookies_file, h264_compat, download_playlist, create_subfolder, cookies_text),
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
    active_statuses = {"starting", "downloading", "item_finished", "remuxing"}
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