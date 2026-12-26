"""Optional Spotify Connect playback with a browser-bound OAuth session."""

import base64
import hashlib
import json
import os
import secrets
from time import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from flask import jsonify, redirect, request, session

from library import TRACK_URI

ACCOUNTS = "https://accounts.spotify.com"
PLAYER = "https://api.spotify.com/v1/me/player/play"


def spotify_request(url, *, method, body, headers):
    try:
        with urlopen(Request(url, data=body, headers=headers, method=method), timeout=12) as response:
            return response.status, json.load(response) if response.status != 204 else None
    except HTTPError as error:
        return error.code, None
    except (URLError, TimeoutError, ValueError):
        return 503, None


def register_spotify(app, connect, *, enabled=True):
    client_id = os.getenv("MOODIFY_SPOTIFY_CLIENT_ID")
    redirect_uri = os.getenv("MOODIFY_SPOTIFY_REDIRECT", "http://127.0.0.1:5000/api/playback/spotify/callback")
    callback = urlsplit(redirect_uri)
    configured = bool(
        enabled and client_id and app.secret_key and callback.path == "/api/playback/spotify/callback"
        and (callback.scheme == "https" or callback.scheme == "http" and callback.hostname == "127.0.0.1")
    )

    def stored_token():
        key = session.get("spotify_session") if configured else None
        if not key:
            return None
        with connect() as connection:
            row = connection.execute(
                "SELECT data FROM spotify_tokens WHERE id = ?", (key,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def store_token(token):
        if not session.get("spotify_session"):
            session["spotify_session"] = secrets.token_urlsafe(32)
        with connect() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO spotify_tokens VALUES (?, ?)",
                (session["spotify_session"], json.dumps(token)),
            )

    def exchange(fields, previous=None):
        status, payload = spotify_request(
            ACCOUNTS + "/api/token", method="POST",
            body=urlencode({"client_id": client_id, **fields}).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if (
            status != 200 or not isinstance(payload, dict) or not isinstance(payload.get("access_token"), str)
            or not payload["access_token"] or type(payload.get("expires_in")) is not int
            or payload["expires_in"] <= 0
        ):
            return None
        token = {
            "access_token": payload["access_token"],
            "refresh_token": payload.get("refresh_token") or (previous or {}).get("refresh_token"),
            "expires": time() + payload["expires_in"],
        }
        store_token(token)
        return token

    @app.get("/api/playback/spotify")
    def spotify_status():
        return jsonify(configured=configured, connected=bool(stored_token()))

    @app.get("/api/playback/spotify/connect")
    def spotify_connect():
        if not configured:
            return jsonify(error="La connexion Spotify n’est pas configurée."), 503
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        digest = hashlib.sha256(verifier.encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        session["spotify_oauth"] = [state, verifier, time() + 600]
        return redirect(ACCOUNTS + "/authorize?" + urlencode({
            "response_type": "code", "client_id": client_id, "scope": "user-modify-playback-state",
            "redirect_uri": redirect_uri, "state": state,
            "code_challenge_method": "S256", "code_challenge": challenge,
        }))

    @app.get("/api/playback/spotify/callback")
    def spotify_callback():
        pending = session.pop("spotify_oauth", None) if configured else None
        state, code = request.args.get("state", ""), request.args.get("code", "")
        if not pending or pending[2] < time() or not secrets.compare_digest(pending[0].encode(), state.encode()) or not code:
            return redirect("/?spotify=cancelled")
        token = exchange({
            "grant_type": "authorization_code", "code": code,
            "redirect_uri": redirect_uri, "code_verifier": pending[1],
        })
        return redirect("/?spotify=connected" if token else "/?spotify=failed")

    @app.post("/api/playback/spotify/disconnect")
    def spotify_disconnect():
        if request.headers.get("X-Moodify") != "1":
            return jsonify(error="Requête refusée."), 403
        key = session.pop("spotify_session", None) if configured else None
        if key:
            with connect() as connection:
                connection.execute("DELETE FROM spotify_tokens WHERE id = ?", (key,))
        return jsonify(connected=False)

    @app.post("/api/playback/spotify/play")
    def spotify_play():
        if request.headers.get("X-Moodify") != "1":
            return jsonify(error="Requête refusée."), 403
        data = request.get_json()
        uris = data.get("uris") if isinstance(data, dict) else None
        if not isinstance(uris, list) or not 1 <= len(uris) <= 40 or any(
            not isinstance(uri, str) or not TRACK_URI.fullmatch(uri) for uri in uris
        ):
            return jsonify(error="La file Spotify est invalide."), 400
        token = stored_token()
        if not token:
            return jsonify(error="Connecte Spotify pour lancer la file."), 401
        if token["expires"] < time() + 30:
            token = exchange({"grant_type": "refresh_token", "refresh_token": token["refresh_token"]}, token) if token["refresh_token"] else None
        if not token:
            return jsonify(error="La session Spotify a expiré. Reconnecte ton compte."), 401
        status, _ = spotify_request(
            PLAYER, method="PUT", body=json.dumps({"uris": uris}).encode(),
            headers={"Authorization": "Bearer " + token["access_token"], "Content-Type": "application/json"},
        )
        if status == 204:
            return jsonify(started=True)
        errors = {
            401: "La session Spotify a expiré. Reconnecte ton compte.",
            403: "Spotify a refusé la lecture. Vérifie ton abonnement Premium et l’accès à l’application.",
            404: "Ouvre Spotify sur l’appareil qui doit lire le set et réessaie.",
            429: "Spotify reçoit trop de requêtes. Réessaie dans un instant.",
        }
        return jsonify(error=errors.get(status, "Spotify n’a pas confirmé le démarrage de la lecture.")), (
            status if status in errors else 502
        )
