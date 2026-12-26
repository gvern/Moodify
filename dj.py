"""Build a listening queue from the library and declared guest preferences."""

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


def build_set(tracks, tags, context, guests, profile, length, excluded=()):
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
        candidates.append((track, matches, level, reasons))

    queue = []
    recent_artists = []
    recent_titles = set()
    energy = PROFILES[profile]
    for slot in range(length):
        target = energy[min(2, 3 * slot // length)]
        best = None
        best_score = float("-inf")
        for candidate in candidates:
            track, matches, level, reasons = candidate
            title_key = normalize(track["title"]), normalize(track["artist"])
            if title_key in recent_titles:
                continue
            artist = title_key[1]
            score = (
                3 * min(3, len(reasons))
                + sum(4 / (1 + exposure[index]) for index in matches)
                + (0 if level is None else 3 - 2 * abs(target - level))
                + 0.25 * track["liked"]
                - (5 if artist and artist in recent_artists else 0)
            )
            if score > best_score:
                best = candidate
                best_score = score
        if best is None:
            break
        track, matches, level, reasons = best
        key = normalize(track["title"]), normalize(track["artist"])
        recent_titles.add(key)
        recent_artists = [*recent_artists[-2:], key[1]]
        for index in matches:
            exposure[index] += 1
        queue.append({
            "track": track,
            "reasons": reasons,
            "guests": [guests[index]["name"] for index in matches],
            "energy": None if level is None else ["Calme", "Modérée", "Énergique"][round(level)],
        })
    return queue
