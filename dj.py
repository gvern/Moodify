"""Build a listening queue from the library and declared guest preferences."""

import hashlib

from library import normalize, rank

ENERGY = {
    "calme": 0, "doux": 0, "feutre": 0, "chill": 0,
    "modere": 1, "groove": 1,
    "energique": 2, "dansant": 2, "intense": 2,
}
PROFILES = {
    "steady": (1, 1, 1),
    "soft": (0, 0, 0),
    "rise": (0, 1, 2),
    "high": (2, 2, 2),
}


def terms(values):
    return {normalize(value) for value in values if normalize(value)}


def build_set(tracks, tags, context, guests, profile, length, excluded=(), *, playlists=None, feedback=None, seed="", historical_score=None):
    playlists = playlists or {}
    feedback = feedback or {}
    context_words = set(normalize(context).split()) - {"de", "du", "la", "le", "des", "un", "une", "et", "en", "a"}
    wanted = [terms(guest["likes"]) for guest in guests]
    avoided = set().union(*(terms(guest["avoid"]) for guest in guests))
    exposure = [0] * len(guests)
    ranked_context = rank(tracks, tags, context, limit=None)
    context_by_id = {match["track"]["id"]: match["reasons"] for match in ranked_context}
    candidates = []
    excluded = set(excluded)
    for track in tracks:
        if track["id"] in excluded or not track["url"]:
            continue
        labels = tags.get(track["id"], {})
        moods = terms(labels.get("moods", []))
        inferred_mood = False
        if not moods:
            hints = {
                word for key in track["playlists"] if key in playlists
                for word in normalize(playlists[key]).split() if word in ENERGY
            }
            if hints and len({ENERGY[hint] for hint in hints}) == 1:
                moods = hints
                inferred_mood = True
        features = terms([
            track["title"], track["artist"], track["album"],
            *labels.get("genres", []), labels.get("language", ""),
        ]) | moods
        if avoided & features:
            continue
        matches = [index for index, preferences in enumerate(wanted) if features & preferences]
        levels = [ENERGY[mood] for mood in moods if mood in ENERGY]
        level = sum(levels) / len(levels) if levels else None
        reasons = context_by_id.get(track["id"], [])
        if inferred_mood:
            history_mood_hint = ["Ambiance estimée d’après les playlists"]
        else:
            history_mood_hint = []
        matching_playlists = [
            playlists[key] for key in track["playlists"]
            if key in playlists and context_words & set(normalize(playlists[key]).split())
        ]
        rating = feedback.get(track["id"], (0, 0))
        played, skipped = rating
        # Shrink early feedback toward neutral so one skip does not bury a track.
        preference = (played - skipped) / (played + skipped + 3)
        variation = int.from_bytes(hashlib.blake2s(
            f"{seed}:{track['id']}".encode(), digest_size=2
        ).digest(), "big") / 65535 if seed else 0
        historical, history_reasons, forgotten, familiar = (
            historical_score(track) if historical_score else (0, [], False, track["liked"])
        )
        candidates.append((
            track, matches, level, reasons, matching_playlists, preference, variation,
            historical, [*history_reasons, *history_mood_hint], forgotten, familiar,
        ))

    queue = []
    recent_artists = []
    recent_titles = set()
    energy = PROFILES[profile]
    for slot in range(length):
        target = energy[min(2, 3 * slot // length)]
        best = None
        best_score = float("-inf")
        for candidate in candidates:
            (
                track, matches, level, reasons, matching_playlists, preference, variation,
                historical, history_reasons, forgotten, familiar,
            ) = candidate
            title_key = normalize(track["title"]), normalize(track["artist"])
            if title_key in recent_titles:
                continue
            artist = title_key[1]
            score = (
                3 * min(3, len(reasons))
                + sum(4 / (1 + exposure[index]) for index in matches)
                + (0 if level is None else 3 - 2 * abs(target - level))
                + 2 * bool(matching_playlists)
                + 3 * preference
                + variation
                + historical
                + (0.85 if slot % 4 == 2 and (forgotten or not familiar)
                   and (reasons or matching_playlists or matches or history_reasons) else 0)
                + (0.65 if slot % 4 != 2 and familiar else 0)
                - (5 if artist and artist in recent_artists else 0)
            )
            if score > best_score:
                best = candidate
                best_score = score
        if best is None:
            break
        track, matches, level, reasons, matching_playlists, _, _, _, history_reasons, forgotten, _ = best
        if forgotten:
            history_reasons = [*history_reasons, "Redécouverte · absent de tes écoutes récentes"]
        key = normalize(track["title"]), normalize(track["artist"])
        recent_titles.add(key)
        recent_artists = [*recent_artists[-2:], key[1]]
        for index in matches:
            exposure[index] += 1
        queue.append({
            "track": track,
            "reasons": [*reasons, *(f"Playlist · {name}" for name in matching_playlists[:2]), *history_reasons],
            "guests": [guests[index]["name"] for index in matches],
            "energy": None if level is None else ["Calme", "Modérée", "Énergique"][round(level)],
        })
    return queue


def infer_context(hour, weekend):
    """Treat the clock as a starting hypothesis, with no assumptions about guests."""
    if 5 <= hour < 11:
        return ("Matin", "matin doux café", "soft")
    if 11 <= hour < 14:
        return ("Milieu de journée", "déjeuner léger", "steady")
    if 14 <= hour < 18:
        if weekend:
            return ("Après-midi de week-end", "week-end détente", "steady")
        return ("Après-midi", "concentration calme", "soft")
    if 18 <= hour < 22:
        return ("Début de soirée", "apéro dîner soirée", "rise")
    return ("Fin de soirée", "fin de soirée calme", "soft")
