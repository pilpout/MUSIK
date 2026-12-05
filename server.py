#!/usr/bin/env python3
"""
MUSIK — contrôleur Sonos local (S1/gen1 compatible).
Serveur FastAPI + SoCo. UI servie depuis static/index.html.

Lancer :  python3 server.py   puis ouvrir http://localhost:8080
Depuis l'iPhone (même WiFi) : http://<nom-du-mac>.local:8080
"""

import json
import logging
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path

import soco
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("musik")

BASE_DIR = Path(__file__).resolve().parent
RADIOS_FILE = BASE_DIR / "radios.json"

DEFAULT_RADIOS = [
    {"name": "FIP", "url": "http://icecast.radiofrance.fr/fip-midfi.mp3"},
    {"name": "France Inter", "url": "http://icecast.radiofrance.fr/franceinter-midfi.mp3"},
    {"name": "Radio Nova", "url": "http://novazz.ice.infomaniak.ch/novazz-128.mp3"},
    {"name": "TSF Jazz", "url": "http://tsfjazz.ice.infomaniak.ch/tsfjazz-high.mp3"},
]

app = FastAPI(title="MUSIK")

# ---------------------------------------------------------------------------
# Découverte des enceintes (avec cache)
# ---------------------------------------------------------------------------

_speakers: dict[str, soco.SoCo] = {}   # uid -> SoCo
_last_discovery: float = 0.0
DISCOVERY_TTL = 300  # secondes


def discover(force: bool = False) -> dict[str, soco.SoCo]:
    global _speakers, _last_discovery
    if force or not _speakers or time.time() - _last_discovery > DISCOVERY_TTL:
        log.info("Découverte des enceintes Sonos (multicast SSDP)…")
        found = soco.discover(timeout=5) or set()
        if not found:
            # Fallback : scan IP par IP du sous-réseau (port 1400).
            # Utile quand le multicast est bloqué (partage de connexion, firewall).
            log.info("Multicast sans résultat, scan du sous-réseau…")
            try:
                from soco.discovery import scan_network
                found = scan_network(scan_timeout=1.0) or set()
            except Exception as exc:  # noqa: BLE001
                log.warning("scan_network indisponible : %s", exc)
        if found:
            _speakers = {s.uid: s for s in found}
            _last_discovery = time.time()
            log.info("Trouvé : %s", [s.player_name for s in found])
        elif not _speakers:
            log.warning("Aucune enceinte trouvée (réseau ? firewall ?)")
    return _speakers


def add_speaker_by_ip(ip: str) -> soco.SoCo:
    """Ajoute une enceinte manuellement par son IP (contourne toute découverte)."""
    sp = soco.SoCo(ip)
    _ = sp.player_name  # lève une exception si injoignable
    _speakers[sp.uid] = sp
    return sp


def get_speaker(uid: str) -> soco.SoCo:
    sp = discover().get(uid)
    if sp is None:
        sp = discover(force=True).get(uid)
    if sp is None:
        raise HTTPException(404, f"Enceinte inconnue : {uid}")
    return sp


def speaker_state(sp: soco.SoCo) -> dict:
    """État complet d'une enceinte, tolérant aux erreurs UPnP ponctuelles."""
    state: dict = {
        "uid": sp.uid,
        "name": sp.player_name,
        "ip": sp.ip_address,
        "volume": None,
        "muted": None,
        "playback": "UNKNOWN",
        "track": {},
        "group_coordinator": None,
        "group_members": [],
        "is_coordinator": False,
    }
    try:
        state["volume"] = sp.volume
        state["muted"] = sp.mute
        state["playback"] = sp.get_current_transport_info().get(
            "current_transport_state", "UNKNOWN"
        )
        info = sp.get_current_track_info()
        state["track"] = {
            "title": info.get("title", ""),
            "artist": info.get("artist", ""),
            "album": info.get("album", ""),
            "album_art": info.get("album_art", ""),
            "position": info.get("position", ""),
            "duration": info.get("duration", ""),
        }
        group = sp.group
        if group is not None:
            state["group_coordinator"] = group.coordinator.uid
            state["group_members"] = [m.uid for m in group.members]
            state["is_coordinator"] = group.coordinator.uid == sp.uid
    except Exception as exc:  # noqa: BLE001 — une enceinte injoignable ne casse pas la liste
        state["error"] = str(exc)
        log.warning("Erreur état %s : %s", sp.ip_address, exc)
    return state


# ---------------------------------------------------------------------------
# Modèles
# ---------------------------------------------------------------------------

class VolumeBody(BaseModel):
    volume: int  # 0-100


class UriBody(BaseModel):
    url: str
    title: str = ""


class JoinBody(BaseModel):
    target_uid: str  # coordinateur à rejoindre


class RadioBody(BaseModel):
    name: str
    url: str


class IpBody(BaseModel):
    ip: str


# ---------------------------------------------------------------------------
# API enceintes
# ---------------------------------------------------------------------------

@app.get("/api/speakers")
def list_speakers(refresh: bool = False):
    return [speaker_state(sp) for sp in discover(force=refresh).values()]


@app.post("/api/speakers/by_ip")
def add_by_ip(body: IpBody):
    try:
        sp = add_speaker_by_ip(body.ip.strip())
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"Injoignable à {body.ip} : {exc}") from exc
    return speaker_state(sp)


@app.get("/api/speakers/{uid}")
def get_speaker_state(uid: str):
    return speaker_state(get_speaker(uid))


@app.post("/api/speakers/{uid}/play")
def play(uid: str):
    sp = get_speaker(uid).group.coordinator
    sp.play()
    return {"ok": True}


@app.post("/api/speakers/{uid}/pause")
def pause(uid: str):
    sp = get_speaker(uid).group.coordinator
    try:
        sp.pause()
    except Exception:  # les flux radio ne se mettent pas en pause -> stop
        sp.stop()
    return {"ok": True}


@app.post("/api/speakers/{uid}/next")
def next_track(uid: str):
    get_speaker(uid).group.coordinator.next()
    return {"ok": True}


@app.post("/api/speakers/{uid}/previous")
def previous_track(uid: str):
    get_speaker(uid).group.coordinator.previous()
    return {"ok": True}


@app.post("/api/speakers/{uid}/volume")
def set_volume(uid: str, body: VolumeBody):
    sp = get_speaker(uid)
    sp.volume = max(0, min(100, body.volume))
    return {"ok": True, "volume": sp.volume}


@app.post("/api/speakers/{uid}/mute")
def toggle_mute(uid: str):
    sp = get_speaker(uid)
    sp.mute = not sp.mute
    return {"ok": True, "muted": sp.mute}


@app.post("/api/speakers/{uid}/play_uri")
def play_uri(uid: str, body: UriBody):
    """Joue un flux (radio/stream) sur le groupe de l'enceinte."""
    sp = get_speaker(uid).group.coordinator
    url = body.url.strip()
    try:
        sp.play_uri(url, title=body.title or url)
    except Exception:
        # Certains flux exigent le préfixe UPnP explicite sur les vieux firmwares
        if url.startswith("http"):
            sp.play_uri("x-rincon-mp3radio://" + url.split("://", 1)[1],
                        title=body.title or url)
        else:
            raise
    return {"ok": True}


@app.post("/api/speakers/{uid}/join")
def join_group(uid: str, body: JoinBody):
    sp = get_speaker(uid)
    target = get_speaker(body.target_uid)
    sp.join(target.group.coordinator)
    return {"ok": True}


@app.post("/api/speakers/{uid}/unjoin")
def unjoin_group(uid: str):
    get_speaker(uid).unjoin()
    return {"ok": True}


# ---------------------------------------------------------------------------
# YouTube — extraction audio (yt-dlp) + transcodage MP3 à la volée (ffmpeg)
# ---------------------------------------------------------------------------
# Pourquoi un proxy : les URLs audio de googlevideo sont verrouillées par IP
# et expirent vite. Le serveur télécharge donc le flux lui-même et le re-sert
# aux enceintes en MP3 sur le réseau local, comme une radio.

YTDLP = shutil.which("yt-dlp")
FFMPEG = shutil.which("ffmpeg")

YT_ID_RE = re.compile(
    r"(?:youtube\.com/(?:watch\?.*?v=|shorts/|embed/)|youtu\.be/)([\w-]{11})"
)


def extract_video_id(url: str) -> str:
    m = YT_ID_RE.search(url)
    if not m:
        raise HTTPException(400, "Lien YouTube non reconnu")
    return m.group(1)


def local_ip_towards(dest_ip: str) -> str:
    """IP locale du Mac sur l'interface qui mène à l'enceinte."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((dest_ip, 1400))
        return s.getsockname()[0]
    finally:
        s.close()


def youtube_title(video_id: str) -> str:
    try:
        out = subprocess.run(
            [YTDLP, "--no-playlist", "--skip-download", "--print", "title",
             f"https://www.youtube.com/watch?v={video_id}"],
            capture_output=True, text=True, timeout=15,
        )
        return out.stdout.strip() or "YouTube"
    except Exception:  # noqa: BLE001
        return "YouTube"


class YoutubeBody(BaseModel):
    url: str


@app.post("/api/speakers/{uid}/play_youtube")
def play_youtube(uid: str, body: YoutubeBody):
    if not YTDLP or not FFMPEG:
        raise HTTPException(
            500,
            "yt-dlp et/ou ffmpeg manquants. Installer : "
            "pip3 install yt-dlp --break-system-packages && brew install ffmpeg",
        )
    sp = get_speaker(uid).group.coordinator
    video_id = extract_video_id(body.url)
    title = youtube_title(video_id)
    mac_ip = local_ip_towards(sp.ip_address)
    stream_url = f"http://{mac_ip}:8080/stream/{video_id}.mp3"
    sp.play_uri(stream_url, title=title, force_radio=True)
    return {"ok": True, "title": title}


@app.get("/stream/{video_id}.mp3")
def stream_youtube(video_id: str):
    if not re.fullmatch(r"[\w-]{11}", video_id):
        raise HTTPException(400, "ID vidéo invalide")
    if not YTDLP or not FFMPEG:
        raise HTTPException(500, "yt-dlp/ffmpeg manquants")

    def generate():
        ytdlp = subprocess.Popen(
            [YTDLP, "--no-playlist", "-f", "bestaudio", "-o", "-",
             f"https://www.youtube.com/watch?v={video_id}"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        ffmpeg = subprocess.Popen(
            [FFMPEG, "-i", "pipe:0", "-vn", "-acodec", "libmp3lame",
             "-b:a", "192k", "-f", "mp3", "pipe:1"],
            stdin=ytdlp.stdout, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        ytdlp.stdout.close()  # laisse ffmpeg recevoir SIGPIPE si le client coupe
        try:
            while chunk := ffmpeg.stdout.read(8192):
                yield chunk
        finally:
            for proc in (ffmpeg, ytdlp):
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        log.info("Fin du stream %s", video_id)

    return StreamingResponse(generate(), media_type="audio/mpeg")


# ---------------------------------------------------------------------------
# API radios favorites
# ---------------------------------------------------------------------------

def load_radios() -> list[dict]:
    if not RADIOS_FILE.exists():
        RADIOS_FILE.write_text(
            json.dumps(DEFAULT_RADIOS, ensure_ascii=False, indent=2), "utf-8"
        )
    return json.loads(RADIOS_FILE.read_text("utf-8"))


def save_radios(radios: list[dict]) -> None:
    RADIOS_FILE.write_text(json.dumps(radios, ensure_ascii=False, indent=2), "utf-8")


@app.get("/api/radios")
def list_radios():
    return load_radios()


@app.post("/api/radios")
def add_radio(body: RadioBody):
    radios = load_radios()
    radios.append({"name": body.name, "url": body.url})
    save_radios(radios)
    return radios


@app.delete("/api/radios/{index}")
def delete_radio(index: int):
    radios = load_radios()
    if not 0 <= index < len(radios):
        raise HTTPException(404, "Index radio invalide")
    radios.pop(index)
    save_radios(radios)
    return radios


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------

app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/")
def index():
    return FileResponse(BASE_DIR / "static" / "index.html")


if __name__ == "__main__":
    discover()  # découverte au démarrage (log immédiat)
    uvicorn.run(app, host="0.0.0.0", port=8080)
