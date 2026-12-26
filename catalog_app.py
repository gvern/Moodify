"""Local web app. Only the selected library export files are persisted."""

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import Flask, jsonify, render_template, request

from dj import PROFILES, build_set
from library import audit, parse_exports, rank


def create_app(database=None):
    app = Flask(__name__, static_url_path="/assets")
    app.config["MAX_CONTENT_LENGTH"] = 48 * 1024 * 1024
    database = Path(database or os.getenv("MOODIFY_DB", "~/.moodify/library.sqlite3")).expanduser()

    @contextmanager
    def connect():
        database.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(database)
        try:
            with connection:
                connection.execute("CREATE TABLE IF NOT EXISTS catalog (id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
                connection.execute("CREATE TABLE IF NOT EXISTS tags (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
                yield connection
        finally:
            connection.close()

    def load(connection):
        row = connection.execute("SELECT data FROM catalog WHERE id = 1").fetchone()
        catalog = json.loads(row[0]) if row else parse_exports([{"tracks": []}])
        tags = {key: json.loads(data) for key, data in connection.execute("SELECT id, data FROM tags")}
        return catalog, tags

    @app.get("/")
    def index():
        return render_template("catalog.html")

    @app.get("/api/catalog")
    def catalog():
        with connect() as connection:
            catalog, tags = load(connection)
        return jsonify(catalog=catalog, tags=tags, audit=audit(catalog, tags))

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
        context = data.get("context", "")
        profile = data.get("profile", "steady")
        length = data.get("length", 12)
        guests = data.get("guests", [])
        excluded = data.get("excluded", [])
        if (
            not isinstance(context, str) or len(context) > 300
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
        return jsonify(build_set(catalog["tracks"], tags, context, guests, profile, length, excluded))

    @app.errorhandler(413)
    def too_large(_):
        return jsonify(error="L’import dépasse 48 Mo."), 413

    return app
