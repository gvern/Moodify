"""Chronological offline evaluation of Moodify's history-only ranking."""

import argparse
import json
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from dj import build_set
from history import history_tracks, initialize_history, preferences


def evaluate(connection, cutoff, limit=12):
    targets = list(connection.execute("""
        SELECT uri, moment FROM listening_history
        WHERE ended >= ? AND positive = 1 ORDER BY ended, uri
    """, (cutoff,)))
    training = sqlite3.connect(":memory:")
    try:
        initialize_history(training)
        training.executemany("INSERT INTO listening_history VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             connection.execute("SELECT * FROM listening_history WHERE ended < ?", (cutoff,)))
        tracks = list(history_tracks(training))
        known = {track["id"] for track in tracks}
        global_counts = Counter(dict(training.execute("""
            SELECT uri, COUNT(*) FROM listening_history WHERE positive = 1 GROUP BY uri
        """)))
        moments = {}
        for moment in set(moment for _, moment in targets):
            counts = dict(training.execute("""
                SELECT uri, COUNT(*) FROM listening_history WHERE positive = 1 AND moment = ? GROUP BY uri
            """, (moment,)))
            baseline = sorted(global_counts, key=lambda uri: (-counts.get(uri, 0), -global_counts[uri], uri))[:limit]
            score = preferences(training, moment, cutoff)
            model = [item["track"]["id"] for item in build_set(
                tracks, {}, "", [], "steady", limit, historical_score=score,
            )]
            moments[moment] = tuple(
                {uri: index + 1 for index, uri in enumerate(order)} for order in (baseline, model)
            )
        eligible = sum(uri in known for uri, _ in targets)
        output = {"test_events": len(targets), "known_track_events": eligible,
                  "first_time_track_events": len(targets) - eligible, "cutoff_utc": datetime.fromtimestamp(cutoff, timezone.utc).isoformat(),
                  "k": limit}
        for index, name in enumerate(("most_frequent_at_this_time", "moodify_history_rank")):
            ranks = [moments[moment][index].get(uri) for uri, moment in targets if uri in known]
            output[name] = {
                "hit_rate": sum(rank is not None for rank in ranks) / eligible if eligible else None,
                "mean_reciprocal_rank": sum(1 / rank for rank in ranks if rank) / eligible if eligible else None,
            }
        return output
    finally:
        training.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--cutoff", required=True, help="UTC date YYYY-MM-DD separating past and test events")
    args = parser.parse_args()
    cutoff = int(datetime.strptime(args.cutoff, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
    connection = sqlite3.connect(args.database.expanduser().resolve().as_uri() + "?mode=ro", uri=True)
    try:
        print(json.dumps(evaluate(connection, cutoff), indent=2))
    finally:
        connection.close()
