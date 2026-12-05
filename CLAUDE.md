# MUSIK — contrôleur Sonos local

Application web locale pour contrôler des enceintes Sonos **S1 / gen1** (Play:1, Play:3, Play:5 gen1…) sans dépendre de l'app Sonos officielle. Motivation : l'app Sonos n'est plus mise à jour pour le macOS de l'utilisateur ; les enceintes, elles, restent pilotables via leur API locale UPnP.

## Architecture

- `server.py` — serveur FastAPI + SoCo (bibliothèque Python de contrôle Sonos via UPnP). Sert aussi l'UI.
- `static/index.html` — interface web responsive single-file (HTML/CSS/JS vanilla, aucun framework). Accessible depuis le Mac ET l'iPhone sur le même WiFi : `http://<nom-du-mac>.local:8080`.
- `radios.json` — stations radio favorites (créé au premier lancement, éditable).

## Lancer

```bash
pip3 install -r requirements.txt --break-system-packages
python3 server.py
# puis ouvrir http://localhost:8080
```

## État actuel (v1.1)

Fonctionne : découverte des enceintes (SSDP + fallback scan réseau + ajout par IP), état de lecture, play/pause/next/prev, volume + mute, groupes (join/unjoin), lecture de flux radio, stations favorites CRUD, **YouTube audio** (lien collé → yt-dlp extrait → ffmpeg transcode MP3 à la volée → l'enceinte lit `/stream/{video_id}.mp3` servi par le serveur ; proxy nécessaire car les URLs googlevideo sont IP-locked et périssables). Dépendances système : yt-dlp (pip) + ffmpeg (brew).

Contexte réseau utilisateur : MacBook en partage de connexion iPhone ; une enceinte Sonos câblée en Ethernet au Mac avec Partage Internet macOS (WiFi→Ethernet), les autres en maillage SonosNet. Le multicast SSDP peut être capricieux dans cette config, d'où les fallbacks.

## Étape 2 prévue : Spotify

Le compte Spotify de l'utilisateur est (probablement) encore lié dans le système Sonos — les credentials des services sont stockés dans les enceintes, pas dans l'app. Plan :

1. Tester `soco.plugins.sharelink.ShareLinkPlugin` : `add_share_link_to_queue("https://open.spotify.com/track/…")`. Si ça passe, la voie native marche.
2. Si OK : intégrer l'API Web Spotify (recherche) → ajout à la queue via ShareLink.
3. Si KO : fallback `librespot` sur le Mac (les enceintes deviennent cible Spotify Connect via re-streaming HTTP local).

## Notes techniques S1/gen1

- Pas d'AirPlay sur ces modèles.
- Flux radio : `play_uri(url)` suffit dans la plupart des cas ; certains flux exigent le préfixe `x-rinconmpeg://`.
- La découverte utilise SSDP multicast : le Mac et les enceintes doivent être sur le même sous-réseau ; le firewall macOS peut bloquer — autoriser Python si rien n'est découvert.
- SoCo est synchrone ; les appels sont exécutés dans le threadpool FastAPI (endpoints `def`, pas `async def`) pour ne pas bloquer l'event loop.
