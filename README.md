# MUSIK 🎵

Contrôleur local pour enceintes Sonos S1/gen1 — indépendant de l'app Sonos officielle.

## Installation (une fois)

```bash
cd ~/Desktop/MUSIK
pip3 install -r requirements.txt --break-system-packages
```

## Lancer

```bash
python3 server.py
```

Puis ouvrir :

- Sur le Mac : http://localhost:8080
- Sur l'iPhone (même WiFi) : http://NOM-DU-MAC.local:8080
  (le nom exact est dans Réglages Système → Général → Partage)

Astuce iPhone : Safari → Partager → « Sur l'écran d'accueil » pour avoir MUSIK comme une app.

## YouTube

Nouvelle dépendance système : ffmpeg (une fois) :

```bash
brew install ffmpeg
```

Puis dans l'interface, section YouTube : coller un lien → ▶ Écouter. Le serveur extrait l'audio et le diffuse aux enceintes (compte 3-5 s de démarrage, c'est le tampon Sonos). yt-dlp casse parfois quand YouTube change son API : `pip3 install -U yt-dlp --break-system-packages` règle ça.

## Fonctions v1

Découverte automatique des enceintes, lecture/pause, piste suivante/précédente, volume, mute, groupes multi-pièces, radios favorites (ajout/suppression, stockées dans `radios.json`).

## Dépannage — « Aucune enceinte trouvée »

Cas fréquent : le Mac est en partage de connexion (hotspot iPhone) et les enceintes ne sont connectées à aucun réseau. Solution SonosNet (recommandée, définitive) :

1. Adaptateur USB-C→Ethernet sur le MacBook + câble Ethernet vers UNE enceinte (port à l'arrière).
2. Réglages Système → Général → Partage → Partage Internet : partager « WiFi » vers « Ethernet ». Activer.
3. L'enceinte câblée rejoint le réseau ; les autres enceintes S1 se connectent entre elles automatiquement (maillage SonosNet, sans WiFi).
4. Relancer MUSIK. En dernier recours, ajouter l'enceinte par IP dans l'interface (IP visible : `ping sonos` ou table DHCP du partage, souvent 192.168.2.x).

Autres causes : firewall macOS bloquant Python (Réglages Système → Réseau → Coupe-feu) ; Mac et enceintes sur des sous-réseaux différents.

## Suite prévue

Spotify (recherche + lecture via le compte lié aux enceintes) — voir CLAUDE.md.
