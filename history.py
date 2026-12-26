"""Private, local aggregates from Spotify's extended streaming history."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import exp, log1p
from zoneinfo import ZoneInfo

from dj import infer_context
from library import TRACK_URI, normalize, string


def initialize_history(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS listening_history (
            uri TEXT NOT NULL, ended INTEGER NOT NULL, ms INTEGER NOT NULL,
            title TEXT NOT NULL, artist TEXT NOT NULL, album TEXT NOT NULL,
            moment TEXT NOT NULL, positive INTEGER NOT NULL, negative INTEGER NOT NULL,
            PRIMARY KEY (uri, ended, ms)
        )
    """)


def parse_history(documents, zone):
    records = []
    skipped = 0
    recognized = False
    for document in documents:
        if not isinstance(document, list):
            raise ValueError("Sélectionne les fichiers JSON de l’historique Spotify étendu.")
        for row in document:
            if not isinstance(row, dict):
                skipped += 1
                continue
            recognized |= "spotify_track_uri" in row and "ts" in row and "ms_played" in row
            uri = string(row, "spotify_track_uri")
            title = string(row, "master_metadata_track_name")
            ms = row.get("ms_played")
            if not TRACK_URI.fullmatch(uri) or not title or type(ms) is not int or ms < 0:
                skipped += 1
                continue
            try:
                ended = datetime.fromisoformat(row.get("ts"))
                if ended.tzinfo is None:
                    raise ValueError("Timestamp must include a UTC offset")
                started = (ended - timedelta(milliseconds=ms)).astimezone(zone)
                timestamp = int(ended.timestamp())
            except (TypeError, ValueError, OverflowError):
                skipped += 1
                continue
            moment = infer_context(started.hour, started.weekday() >= 5)[0]
            complete = row.get("reason_end") == "trackdone"
            explicit_skip = row.get("skipped") is True or row.get("reason_end") == "fwdbtn"
            records.append((
                uri, timestamp, ms, title,
                string(row, "master_metadata_album_artist_name"),
                string(row, "master_metadata_album_album_name"), moment,
                int(not explicit_skip and (ms >= 45_000 or (complete and ms >= 10_000))),
                int(explicit_skip and ms < 30_000),
            ))
    if not recognized:
        raise ValueError("Aucun événement au format Spotify étendu n’a été trouvé.")
    return records, skipped


def history_summary(connection):
    count, tracks, first, last = connection.execute(
        "SELECT COUNT(*), COUNT(DISTINCT uri), MIN(ended), MAX(ended) FROM listening_history"
    ).fetchone()
    return {
        "events": count, "tracks": tracks,
        "first": datetime.fromtimestamp(first, timezone.utc).date().isoformat() if first is not None else None,
        "last": datetime.fromtimestamp(last, timezone.utc).date().isoformat() if last is not None else None,
    }


def history_tracks(connection):
    for uri, title, artist, album in connection.execute("""
        SELECT uri, title, artist, album FROM (
            SELECT uri, title, artist, album,
                ROW_NUMBER() OVER (PARTITION BY uri ORDER BY ended DESC, ms DESC) AS position
            FROM listening_history
            WHERE positive = 1
        ) WHERE position = 1
    """):
        yield {
            "id": uri, "title": title, "artist": artist, "album": album,
            "url": "https://open.spotify.com/track/" + uri.rsplit(":", 1)[-1],
            "liked": False, "playlists": [], "history_only": True,
        }


@dataclass
class Affinity:
    positive: float = 0
    negative: float = 0
    total_positive: int = 0
    last_positive: int = 0

    def observe(self, positive, negative, count, last_positive):
        self.positive += positive
        self.negative += negative
        self.total_positive += count
        self.last_positive = max(self.last_positive, last_positive)

    def signal(self):
        confidence = min(1.0, log1p(self.positive + self.negative) / 2)
        return confidence * (self.positive - 1.4 * self.negative) / (self.positive + self.negative + 2)


def preferences(connection, moment, now, periods=(), people=()):
    periods, people = tuple(periods), tuple(people)
    by_track = {}
    by_artist = {}
    local_track = {}
    local_artist = {}
    associated = {}
    # Aggregate after decay and use the same local moment buckets as the DJ.
    for uri, artist, bucket, ended, positive, negative in connection.execute("""
        SELECT uri, artist, moment, ended, positive, negative FROM listening_history
        WHERE positive = 1 OR negative = 1
    """):
        if ended > now:
            continue
        decay = 0.2 + 0.8 * exp(-(now - ended) / (180 * 86400))
        artist = normalize(artist)
        values = (decay * positive, decay * negative, positive, ended if positive else 0)
        if positive:
            for index, group in enumerate((periods, people)):
                for label, start, end in group:
                    if start <= ended < end:
                        counts = associated.setdefault(uri, {})
                        key = (index, label)
                        counts[key] = counts.get(key, 0) + 1
        by_track.setdefault(uri, Affinity()).observe(*values)
        if artist:
            by_artist.setdefault(artist, Affinity()).observe(*values)
        if moment and bucket == moment:
            local_track.setdefault(uri, Affinity()).observe(*values)
            if artist:
                local_artist.setdefault(artist, Affinity()).observe(*values)

    def score(track):
        key = track["id"]
        artist = normalize(track["artist"])
        empty = Affinity()
        overall = by_track.get(key, empty)
        contextual = local_track.get(key, empty)
        artist_context = local_artist.get(artist, empty)
        artist_overall = by_artist.get(artist, empty)
        gain = (
            1.45 * overall.signal() + 2.6 * contextual.signal()
            + 0.75 * artist_context.signal() + 0.25 * artist_overall.signal()
        )
        reasons = []
        if contextual.total_positive >= 2 and contextual.signal() > 0:
            reasons.append("Déjà écouté à ce moment de la journée")
        elif artist_context.total_positive >= 3 and artist_context.signal() > 0.2:
            reasons.append("Artiste souvent écouté à ce moment")
        for (kind, label), count in sorted(associated.get(key, {}).items(), key=lambda item: -item[1])[:2]:
            gain += min(4.0, log1p(count) + (2.5 if kind == 0 else 0.5))
            reasons.append(f"Écouté pendant · {label}" if kind == 0 else f"Période associée à · {label}")
        forgotten = (
            overall.total_positive >= 2 and overall.signal() > 0
            and now - overall.last_positive > 90 * 86400
        )
        familiar = overall.total_positive >= 3 or track["liked"]
        if overall.last_positive and now - overall.last_positive < 2 * 86400:
            gain -= 0.6
        return gain, reasons, forgotten, familiar

    return score
