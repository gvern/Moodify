"""Spotify export normalization and local catalog queries."""

import re
import unicodedata
from collections import Counter, defaultdict

TRACK_URI = re.compile(r"spotify:track:([a-zA-Z0-9]{22})")
CONTEXT = {
    "calme": {"calme", "diner", "lecture", "concentration", "dormir"},
    "energique": {"energie", "energique", "sport", "bricoler", "danser"},
    "instrumental": {"instrumental", "instrumentale", "sans paroles"},
}
LANGUAGES = {
    "francais": {"francais", "francaise"},
    "anglais": {"anglais", "anglaise"},
    "italien": {"italien", "italienne"},
    "espagnol": {"espagnol", "espagnole"},
    "portugais": {"portugais", "portugaise"},
    "allemand": {"allemand", "allemande"},
}


def normalize(value):
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(re.findall(r"\w+", "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )))


def string(record, *keys):
    for key in keys:
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def parse_exports(documents):
    tracks = {}
    saved_albums = []
    playlists = []
    skipped = 0

    def add(record, source, slot):
        nonlocal skipped
        if not isinstance(record, dict):
            skipped += 1
            return None
        uri = string(record, "uri", "trackUri", "spotifyTrackUri")
        title = string(record, "track", "trackName", "name")
        artist = string(record, "artist", "artistName")
        album = string(record, "album", "albumName")
        if uri.startswith("spotify:episode:") or not title:
            skipped += 1
            return None
        match = TRACK_URI.fullmatch(uri)
        key = uri if match else f"local:{uri}" if uri.startswith("spotify:local:") else f"unresolved:{source}:{slot}"
        track = tracks.setdefault(key, {
            "id": key, "title": title, "artist": artist, "album": album,
            "url": f"https://open.spotify.com/track/{match[1]}" if match else "",
            "liked": False, "playlists": [],
        })
        for field, value in (("artist", artist), ("album", album)):
            if not track[field]:
                track[field] = value
        if source == "liked":
            track["liked"] = True
        elif source not in track["playlists"]:
            track["playlists"].append(source)
        return key

    recognized = False
    for index, document in enumerate(documents):
        if not isinstance(document, dict):
            continue
        if isinstance(document.get("tracks"), list):
            recognized = True
            for slot, track in enumerate(document["tracks"]):
                add(track, "liked", f"{index}:{slot}")
            if isinstance(document.get("albums"), list):
                for record in document["albums"]:
                    if isinstance(record, dict):
                        album = {
                            "title": string(record, "album", "name", "albumName"),
                            "artist": string(record, "artist", "artistName"),
                            "uri": string(record, "uri"),
                        }
                        if album not in saved_albums:
                            saved_albums.append(album)
        if isinstance(document.get("playlists"), list):
            recognized = True
            for entry in document["playlists"]:
                if not isinstance(entry, dict):
                    continue
                items = entry.get("items")
                if not isinstance(items, list):
                    continue
                key = f"playlist:{len(playlists)}"
                ids = []
                for slot, item in enumerate(items):
                    record = item.get("track") if isinstance(item, dict) else None
                    track_id = add(record, key, slot)
                    if track_id:
                        ids.append(track_id)
                playlists.append({
                    "id": key, "name": string(entry, "name") or "Sans nom",
                    "entries": len(ids), "unique": len(set(ids)),
                    "repeated": len(ids) - len(set(ids)),
                })
    if not recognized:
        raise ValueError("Sélectionne les fichiers YourLibrary.json et Playlist*.json de Spotify.")
    return {"tracks": list(tracks.values()), "saved_albums": saved_albums,
            "playlists": playlists, "skipped": skipped}


def album_key(track):
    return normalize(track["album"]), normalize(track["artist"])


def audit(catalog, tags):
    tracks = catalog["tracks"]
    groups = defaultdict(list)
    candidates = defaultdict(list)
    for track in tracks:
        if track["album"] and track["liked"]:
            groups[album_key(track)].append(track)
        if track["artist"]:
            candidates[normalize(track["title"]), normalize(track["artist"])].append(track)
    playlists = catalog["playlists"]
    overlaps = Counter()
    for track in tracks:
        if track["liked"]:
            overlaps.update(track["playlists"])
    duplicates = [group for group in candidates.values() if len(group) > 1]
    return {
        "tracks": len(tracks), "history_only": sum(bool(t.get("history_only")) for t in tracks),
        "liked": sum(t["liked"] for t in tracks),
        "saved": len(catalog["saved_albums"]), "skipped": catalog["skipped"],
        "without_uri": sum(not t["url"] for t in tracks),
        "genre": sum(bool(tags.get(t["id"], {}).get("genres")) for t in tracks),
        "language": sum(bool(tags.get(t["id"], {}).get("language")) for t in tracks),
        "moments": sum(bool(tags.get(t["id"], {}).get("moods")) for t in tracks),
        "duplicates": len(duplicates),
        "multi_playlist": sum(len(t["playlists"]) > 1 for t in tracks),
        "duplicate_examples": sorted(duplicates, key=len, reverse=True)[:12],
        "albums": sorted((group for group in groups.values() if len(group) > 1),
                         key=len, reverse=True)[:12],
        "playlists": [{**p, "liked": overlaps[p["id"]]} for p in playlists],
    }


def rank(tracks, tags, query, *, limit=10):
    words = set(normalize(query).split())
    if not words:
        return []
    phrase = " " + " ".join(normalize(query).split()) + " "
    requested_language = {label for label, aliases in LANGUAGES.items() if words & aliases}
    moods = {label for label, aliases in CONTEXT.items() if
             any(" " + alias + " " in phrase for alias in aliases)}
    if "instrumental" in moods:
        requested_language.add("instrumental")
        moods.remove("instrumental")
    requested_genres = {
        normalize(genre) for data in tags.values() for genre in data.get("genres", [])
        if normalize(genre) and " " + normalize(genre) + " " in phrase
    }
    matches = []
    for track in tracks:
        data = tags.get(track["id"], {})
        language = normalize(data.get("language", ""))
        genres = {normalize(genre) for genre in data.get("genres", [])}
        if requested_language and language not in requested_language:
            continue
        if requested_genres and not genres & requested_genres:
            continue
        mood_matches = moods & {normalize(mood) for mood in data.get("moods", [])}
        label_words = set(normalize(" ".join([
            track["title"], track["artist"], track["album"], *genres,
        ])).split())
        text_matches = (words - {"de", "du", "la", "le", "des", "un", "une", "pour", "et", "a", "en"}) & label_words
        score = 5 * len(mood_matches) + len(text_matches)
        reasons = sorted(mood_matches | text_matches | (requested_genres & genres))
        if requested_language:
            score += 4
            reasons.append(data["language"])
        if score:
            matches.append((score, track["liked"], track, reasons))
    matches.sort(key=lambda result: (result[0], result[1]), reverse=True)
    return [{"track": track, "reasons": reasons} for _, _, track, reasons in matches[:limit]]
