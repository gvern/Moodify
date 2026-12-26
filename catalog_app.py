"""Local web app. Only the selected library export files are persisted."""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, render_template, request

from dj import PROFILES, build_set, infer_context
from library import audit, normalize, parse_exports, rank
from spotify_playback import register_spotify
from timeline import intervals, validate_timeline
from history import history_summary, history_tracks, initialize_history, parse_history, preferences


def create_app(database=None, *, demo=False):
    app = Flask(__name__, static_url_path="/assets")
    app.secret_key = os.getenv("MOODIFY_SESSION_KEY")
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=os.getenv("MOODIFY_SPOTIFY_REDIRECT", "").startswith("https://"))
    app.config["MAX_CONTENT_LENGTH"] = 48 * 1024 * 1024
    history_zone = ZoneInfo(os.getenv("MOODIFY_HISTORY_TZ", "Europe/Paris"))
    database = Path(database or os.getenv("MOODIFY_DB", "~/.moodify/library.sqlite3")).expanduser()

    @contextmanager
    def connect():
        database.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        connection = sqlite3.connect(database)
        try:
            if app.secret_key and os.getenv("MOODIFY_SPOTIFY_CLIENT_ID") and os.name == "posix":
                database.chmod(0o600)
            with connection:
                connection.execute("CREATE TABLE IF NOT EXISTS catalog (id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
                connection.execute("CREATE TABLE IF NOT EXISTS tags (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
                connection.execute("""CREATE TABLE IF NOT EXISTS dj_feedback (
                    track_id TEXT NOT NULL, moment TEXT NOT NULL,
                    played INTEGER NOT NULL, skipped INTEGER NOT NULL, PRIMARY KEY (track_id, moment)
                )""")
                connection.execute("CREATE TABLE IF NOT EXISTS timeline (id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
                connection.execute("""CREATE TABLE IF NOT EXISTS group_feedback (
                    track_id TEXT NOT NULL, guests TEXT NOT NULL,
                    played INTEGER NOT NULL, skipped INTEGER NOT NULL, PRIMARY KEY (track_id, guests)
                )""")
                connection.execute("CREATE TABLE IF NOT EXISTS spotify_tokens (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
                initialize_history(connection)
                yield connection
        finally:
            connection.close()

    def load(connection):
        row = connection.execute("SELECT data FROM catalog WHERE id = 1").fetchone()
        catalog = json.loads(row[0]) if row else parse_exports([{"tracks": []}])
        known = {track["id"] for track in catalog["tracks"]}
        catalog["tracks"].extend(track for track in history_tracks(connection) if track["id"] not in known)
        tags = {key: json.loads(data) for key, data in connection.execute("SELECT id, data FROM tags")}
        return catalog, tags

    def load_timeline(connection):
        row = connection.execute("SELECT data FROM timeline WHERE id = 1").fetchone()
        return json.loads(row[0]) if row else []

    @app.get("/api/timeline")
    def get_timeline():
        with connect() as connection:
            return jsonify(load_timeline(connection))

    @app.put("/api/timeline")
    def put_timeline():
        try:
            entries = validate_timeline(request.get_json())
        except ValueError as error:
            return jsonify(error=str(error)), 400
        with connect() as connection:
            connection.execute("INSERT OR REPLACE INTO timeline VALUES (1, ?)", (json.dumps(entries),))
        return jsonify(entries)

    @app.get("/")
    def index():
        return render_template("catalog.html")

    @app.get("/api/catalog")
    def catalog():
        with connect() as connection:
            catalog, tags = load(connection)
            summary = history_summary(connection)
        return jsonify(catalog=catalog, tags=tags, audit=audit(catalog, tags), history=summary)

    @app.post("/api/import")
    def import_catalog():
        # Multipart requests can originate from an unrelated website. Require
        # the custom header used by our page so a cross-origin form cannot write.
        if request.headers.get("X-Moodify") != "1":
            return jsonify(error="Requête refusée."), 403
        files = request.files.getlist("files")
        try:
            catalog = parse_exports([json.load(file) for file in files])
        except (ValueError, UnicodeError) as error:
            message = str(error) if type(error) is ValueError else "Un fichier JSON est illisible."
            return jsonify(error=message), 400
        with connect() as connection:
            connection.execute("INSERT OR REPLACE INTO catalog VALUES (1, ?)", (json.dumps(catalog),))
            connection.execute("DELETE FROM tags WHERE id LIKE 'unresolved:%'")
        return jsonify(tracks=len(catalog["tracks"]))

    @app.post("/api/history")
    def import_history():
        if request.headers.get("X-Moodify") != "1":
            return jsonify(error="Requête refusée."), 403
        try:
            records, skipped = parse_history(
                (json.load(file) for file in request.files.getlist("files")), history_zone
            )
        except (ValueError, UnicodeError) as error:
            message = str(error) if type(error) is ValueError else "Un fichier JSON est illisible."
            return jsonify(error=message), 400
        with connect() as connection:
            before = connection.total_changes
            connection.executemany("INSERT OR IGNORE INTO listening_history VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", records)
            added = connection.total_changes - before
            summary = history_summary(connection)
        return jsonify(added=added, duplicates=len(records) - added, skipped=skipped, history=summary)

    @app.post("/api/tags")
    def save_tags():
        data = request.get_json()
        if not isinstance(data, dict) or not isinstance(data.get("ids"), list):
            return jsonify(error="Sélection invalide."), 400
        ids = data["ids"]
        if not ids or any(not isinstance(key, str) for key in ids):
            return jsonify(error="Sélection invalide."), 400
        changes = {}
        for field in ("language", "genres", "moods"):
            if field not in data:
                continue
            value = data[field]
            if field == "language" and isinstance(value, str):
                changes[field] = value.strip()[:80]
            elif field != "language" and isinstance(value, list) and all(isinstance(item, str) for item in value):
                changes[field] = list(dict.fromkeys(item.strip()[:80] for item in value[:30] if item.strip()))
            else:
                return jsonify(error="Étiquette invalide."), 400
        with connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            catalog, existing = load(connection)
            valid_ids = {track["id"] for track in catalog["tracks"]}
            if not set(ids) <= valid_ids:
                return jsonify(error="La bibliothèque a changé. Recharge la page."), 409
            connection.executemany("INSERT OR REPLACE INTO tags VALUES (?, ?)", [
                (key, json.dumps({**existing.get(key, {}), **changes})) for key in set(ids)
            ])
        return jsonify(saved=len(set(ids)))

    @app.get("/api/recommend")
    def recommend():
        with connect() as connection:
            catalog, tags = load(connection)
        return jsonify(rank(catalog["tracks"], tags, request.args.get("q", "")[:300]))

    @app.post("/api/dj")
    def dj():
        data = request.get_json()
        if not isinstance(data, dict):
            return jsonify(error="Session invalide."), 400
        try:
            local_time = datetime.fromisoformat(data["local_time"]) if "local_time" in data else None
        except (ValueError, TypeError):
            return jsonify(error="Heure locale invalide."), 400
        moment, hypothesis, automatic_profile = (
            infer_context(local_time.hour, local_time.weekday() >= 5)
            if local_time else ("", "", "steady")
        )
        context = data.get("context", "")
        profile = data.get("profile", automatic_profile)
        length = data.get("length", 12)
        guests = data.get("guests", [])
        excluded = data.get("excluded", [])
        phase = data.get("phase", "")
        if (
            not isinstance(context, str) or len(context) > 300
            or not isinstance(phase, str) or len(phase) > 60
            or not isinstance(profile, str) or profile not in PROFILES
            or type(length) is not int or not 1 <= length <= 40
            or not isinstance(guests, list) or len(guests) > 20
            or not isinstance(excluded, list) or len(excluded) > 2000
            or any(not isinstance(key, str) for key in excluded)
        ):
            return jsonify(error="Session invalide."), 400
        for guest in guests:
            if (
                not isinstance(guest, dict)
                or not isinstance(guest.get("name"), str)
                or not 1 <= len(guest["name"].strip()) <= 60
                or any(
                    not isinstance(guest.get(field), list)
                    or len(guest[field]) > 30
                    or any(not isinstance(value, str) or len(value) > 80 for value in guest[field])
                    for field in ("likes", "avoid")
                )
            ):
                return jsonify(error="Préférences d’invité invalides."), 400
        with connect() as connection:
            catalog, tags = load(connection)
            feedback = {key: (played, skipped) for key, played, skipped in connection.execute(
                "SELECT track_id, played, skipped FROM dj_feedback WHERE moment = ?", (moment,)
            )}
            timeline = load_timeline(connection)
            date_key = (local_time or datetime.now(history_zone)).date().isoformat()
            guest_names = sorted({normalize(guest["name"]) for guest in guests} - {""})
            phases = [
                entry for entry in timeline if entry["kind"] == "phase" and (
                    normalize(entry["label"]) == normalize(phase) if phase else
                    entry["start"] <= date_key and (not entry["end"] or date_key <= entry["end"])
                )
            ]
            people = [entry for entry in timeline if entry["kind"] == "person" and normalize(entry["label"]) in guest_names]
            if guest_names:
                group_feedback = {key: (played, skipped) for key, played, skipped in connection.execute(
                    "SELECT track_id, played, skipped FROM group_feedback WHERE guests = ?",
                    (json.dumps(guest_names),),
                )}
                feedback = {
                    key: tuple(a + 2 * b for a, b in zip(feedback.get(key, (0, 0)), group_feedback.get(key, (0, 0))))
                    for key in feedback.keys() | group_feedback.keys()
                }
            historical_score = preferences(
                connection, moment, int(datetime.now(timezone.utc).timestamp()),
                intervals(phases, history_zone), intervals(people, history_zone),
            )
        queue = build_set(
            catalog["tracks"], tags, context or hypothesis, guests, profile, length, excluded,
            playlists={playlist["id"]: playlist["name"] for playlist in catalog["playlists"]},
            feedback=feedback, seed=local_time.date().isoformat() if local_time else "",
            historical_score=historical_score,
        )
        if local_time:
            return jsonify(queue=queue, moment=moment, inferred=not bool(context), profile=profile,
                           phases=list(dict.fromkeys(entry["label"] for entry in phases)))
        return jsonify(queue)

    @app.post("/api/dj/feedback")
    def dj_feedback():
        data = request.get_json()
        if not isinstance(data, dict):
            return jsonify(error="Retour invalide."), 400
        key = data.get("track_id")
        moment = data.get("moment")
        action = data.get("action")
        guests = data.get("guests", [])
        valid_moments = {infer_context(hour, weekend)[0] for hour in range(24) for weekend in (False, True)}
        if (
            not isinstance(key, str) or not isinstance(moment, str) or moment not in valid_moments
            or action not in ("played", "skipped")
            or not isinstance(guests, list) or len(guests) > 20
            or any(not isinstance(name, str) or len(name) > 60 for name in guests)
        ):
            return jsonify(error="Retour invalide."), 400
        with connect() as connection:
            catalog, _ = load(connection)
            if not any(track["id"] == key for track in catalog["tracks"]):
                return jsonify(error="Titre inconnu."), 404
            connection.execute("""
                INSERT INTO dj_feedback VALUES (?, ?, ?, ?)
                ON CONFLICT(track_id, moment) DO UPDATE SET
                    played = dj_feedback.played + excluded.played,
                    skipped = dj_feedback.skipped + excluded.skipped
            """, (key, moment, int(action == "played"), int(action == "skipped")))
            group = sorted({normalize(name) for name in guests} - {""})
            if group:
                connection.execute("""
                    INSERT INTO group_feedback VALUES (?, ?, ?, ?)
                    ON CONFLICT(track_id, guests) DO UPDATE SET
                        played = group_feedback.played + excluded.played,
                        skipped = group_feedback.skipped + excluded.skipped
                """, (key, json.dumps(group), int(action == "played"), int(action == "skipped")))
        return jsonify(saved=True)

    @app.errorhandler(413)
    def too_large(_):
        return jsonify(error="L’import dépasse 48 Mo."), 413

    register_spotify(app, connect, enabled=not demo)
    return app
