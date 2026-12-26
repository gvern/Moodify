from io import BytesIO
import json
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from catalog_app import create_app


class CatalogTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.client = create_app(Path(directory.name) / "test.sqlite3").test_client()

    def upload(self, *files):
        return self.client.post("/api/import", headers={"X-Moodify": "1"}, data={
            "files": [(BytesIO(content), name) for name, content in files]
        })

    def demo(self):
        return self.upload(*[(path.name, path.read_bytes()) for path in
                             [Path(__file__).with_name("demo") / name for name in ("YourLibrary.json", "Playlist1.json")]])

    def test_import_audit_and_recommendation(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        with self.client.get("/assets/catalog.js") as asset:
            self.assertEqual(asset.status_code, 200)
        self.assertEqual(self.demo().json["tracks"], 3)
        data = self.client.get("/api/catalog").json
        self.assertEqual(data["audit"]["liked"], 3)
        self.assertEqual(data["audit"]["saved"], 1)
        self.assertEqual(data["audit"]["playlists"][0]["repeated"], 1)
        self.assertEqual(data["audit"]["playlists"][0]["liked"], 1)
        self.assertEqual(len(data["audit"]["albums"][0]), 2)
        selected = [track["id"] for track in data["catalog"]["tracks"] if track["album"] == "Lueurs"]
        response = self.client.post("/api/tags", json={
            "ids": selected, "genres": ["Jazz"], "language": "Instrumental", "moods": ["Calme"],
        })
        self.assertEqual(response.json["saved"], 2)
        response = self.client.get("/api/recommend", query_string={"q": "jazz instrumental calme pour dîner"})
        self.assertEqual({match["track"]["id"] for match in response.json}, set(selected))
        self.assertEqual(self.client.get("/api/recommend?q=francais").json, [])
        self.demo()
        self.assertEqual(self.client.get("/api/catalog").json["audit"]["genre"], 2)

    def test_dj_respects_group_preferences_and_live_exclusions(self):
        self.demo()
        tracks = self.client.get("/api/catalog").json["catalog"]["tracks"]
        jazz = [track["id"] for track in tracks if track["artist"] == "Trio des Aulnes"]
        rock = next(track["id"] for track in tracks if track["artist"] == "Éclats")
        for ids, genre, mood in [(jazz, "Jazz", "Calme"), ([rock], "Rock", "Énergique")]:
            self.client.post("/api/tags", json={"ids": ids, "genres": [genre], "moods": [mood]})
        session = {
            "context": "dîner",
            "profile": "rise",
            "length": 3,
            "guests": [
                {"name": "Camille", "likes": ["jazz"], "avoid": []},
                {"name": "Dominique", "likes": ["rock"], "avoid": []},
            ],
        }
        queue = self.client.post("/api/dj", json=session).json
        self.assertEqual(queue[0]["energy"], "Calme")
        self.assertIn("Camille", queue[0]["guests"])
        self.assertEqual({name for item in queue for name in item["guests"]}, {"Camille", "Dominique"})
        session["guests"][0]["avoid"] = ["Éclats"]
        session["excluded"] = [jazz[0]]
        self.assertEqual([item["track"]["id"] for item in self.client.post("/api/dj", json=session).json], jazz[1:])
        self.assertEqual(self.client.post("/api/dj", json={**session, "profile": []}).status_code, 400)

    def test_proactive_set_uses_local_time_playlist_and_feedback(self):
        self.demo()
        session = {"local_time": "2026-12-26T19:00:00", "length": 3}
        first = self.client.post("/api/dj", json=session).json
        self.assertEqual(first["moment"], "Début de soirée")
        self.assertTrue(first["inferred"])
        self.assertEqual(first["profile"], "rise")
        self.assertIn("Playlist · Dîner", first["queue"][0]["reasons"])
        disliked = first["queue"][0]["track"]["id"]
        preferred = first["queue"][1]["track"]["id"]
        for _ in range(5):
            for key, action in [(disliked, "skipped"), (preferred, "played")]:
                response = self.client.post("/api/dj/feedback", json={
                    "track_id": key, "moment": first["moment"], "action": action,
                })
                self.assertEqual(response.status_code, 200)
        updated = self.client.post("/api/dj", json=session).json
        self.assertEqual(updated["queue"][0]["track"]["id"], preferred)
        morning = self.client.post("/api/dj", json={**session, "local_time": "2026-12-26T08:00:00"}).json
        self.assertEqual(morning["moment"], "Matin")
        self.assertEqual(morning["profile"], "soft")

    def test_history_import_is_cumulative_and_influences_dj(self):
        self.demo()
        source = Path(__file__).with_name("demo") / "Streaming_History_Audio_demo.json"
        def import_batch():
            return self.client.post("/api/history", headers={"X-Moodify": "1"}, data={
                "files": [(BytesIO(source.read_bytes()), source.name)],
            })
        initial = import_batch()
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(initial.json["added"], 3)
        repeated = import_batch()
        self.assertEqual(repeated.json["added"], 0)
        self.assertEqual(repeated.json["duplicates"], 3)
        snapshot = self.client.get("/api/catalog").json
        self.assertEqual(snapshot["history"]["events"], 3)
        self.assertEqual(snapshot["audit"]["history_only"], 1)
        self.assertEqual(snapshot["audit"]["liked"], 3)
        recovered = next(track for track in snapshot["catalog"]["tracks"] if track.get("history_only"))
        self.assertEqual(recovered["title"], "Dernière lumière")
        queue = self.client.post("/api/dj", json={"local_time": "2026-12-26T19:00:00"}).json["queue"]
        match = next(item for item in queue if item["track"]["id"] == recovered["id"])
        self.assertIn("Déjà écouté à ce moment de la journée", match["reasons"])
        timeline = [
            {"kind": "phase", "label": "Vacances d’hiver", "start": "2026-01-03", "end": "2026-01-04"},
            {"kind": "person", "label": "Camille", "start": "2026-01-03", "end": "2026-01-04"},
        ]
        self.assertEqual(self.client.put("/api/timeline", json=timeline).status_code, 200)
        self.assertEqual(self.client.get("/api/timeline").json, timeline)
        session = {"local_time": "2026-12-26T19:00:00", "phase": "Vacances d’hiver"}
        nostalgia = self.client.post("/api/dj", json=session).json
        self.assertEqual(nostalgia["phases"], ["Vacances d’hiver"])
        self.assertIn("Écouté pendant · Vacances d’hiver", nostalgia["queue"][0]["reasons"])
        self.assertNotIn("Période associée à · Camille", nostalgia["queue"][0]["reasons"])
        session["guests"] = [{"name": "camille", "likes": [], "avoid": []}]
        with_guest = self.client.post("/api/dj", json=session).json
        self.assertIn("Période associée à · Camille", with_guest["queue"][0]["reasons"])
        self.assertEqual(self.client.post("/api/dj/feedback", json={
            "track_id": recovered["id"], "moment": "Début de soirée", "action": "played",
        }).status_code, 200)
        self.demo()
        self.assertEqual(self.client.get("/api/catalog").json["history"]["events"], 3)
        self.assertEqual(self.client.post("/api/history").status_code, 403)

    def test_spotify_connect_binds_callback_and_submits_queue(self):
        with TemporaryDirectory() as directory, patch.dict("os.environ", {
            "MOODIFY_SESSION_KEY": "test-key-not-for-deployment", "MOODIFY_SPOTIFY_CLIENT_ID": "test-client",
            "MOODIFY_SPOTIFY_REDIRECT": "http://127.0.0.1:5000/api/playback/spotify/callback",
        }), patch("spotify_playback.spotify_request", side_effect=[
            (200, {"access_token": "fixture-token", "expires_in": 3600, "refresh_token": "fixture-refresh"}),
            (204, None),
        ]) as transport:
            client = create_app(Path(directory) / "spotify.sqlite").test_client()
            track = "spotify:track:DEMO000000000000000001"
            headers = {"X-Moodify": "1"}
            play = "/api/playback/spotify/play"
            self.assertEqual(client.post(play, headers=headers, json={"uris": [track]}).status_code, 401)
            start = client.get("/api/playback/spotify/connect")
            fields = parse_qs(urlsplit(start.location).query)
            self.assertEqual(fields["code_challenge_method"], ["S256"])
            self.assertEqual(fields["scope"], ["user-modify-playback-state"])
            callback = client.get("/api/playback/spotify/callback", query_string={"code": "fixture", "state": "bad"})
            self.assertIn("cancelled", callback.location)
            self.assertEqual(transport.call_count, 0)
            start = client.get("/api/playback/spotify/connect")
            state = parse_qs(urlsplit(start.location).query)["state"][0]
            callback = client.get("/api/playback/spotify/callback", query_string={"code": "fixture", "state": state})
            self.assertIn("connected", callback.location)
            self.assertEqual(client.post(play, json={"uris": [track]}).status_code, 403)
            self.assertEqual(client.post(play, headers=headers, json={"uris": ["https://example.com"]}).status_code, 400)
            self.assertTrue(client.post(play, headers=headers, json={"uris": [track]}).json["started"])
            self.assertEqual(json.loads(transport.call_args.kwargs["body"]), {"uris": [track]})
            self.assertFalse(client.post("/api/playback/spotify/disconnect", headers=headers).json["connected"])
            self.assertEqual(client.post(play, headers=headers, json={"uris": [track]}).status_code, 401)

    def test_invalid_import_keeps_previous_catalog(self):
        self.demo()
        self.assertEqual(self.upload(("bad.json", b"[")).status_code, 400)
        self.assertEqual(self.upload(("unrelated.json", b"{}")).status_code, 400)
        self.assertEqual(self.client.post("/api/import").status_code, 403)
        self.assertEqual(self.client.get("/api/catalog").json["audit"]["tracks"], 3)
        self.assertEqual(self.client.post("/api/tags", json={"ids": ["missing"]}).status_code, 409)


if __name__ == "__main__":
    unittest.main()
