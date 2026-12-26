from io import BytesIO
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
                             sorted(Path(__file__).with_name("demo").glob("*.json"))])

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

    def test_invalid_import_keeps_previous_catalog(self):
        self.demo()
        self.assertEqual(self.upload(("bad.json", b"[")).status_code, 400)
        self.assertEqual(self.upload(("unrelated.json", b"{}")).status_code, 400)
        self.assertEqual(self.client.post("/api/import").status_code, 403)
        self.assertEqual(self.client.get("/api/catalog").json["audit"]["tracks"], 3)
        self.assertEqual(self.client.post("/api/tags", json={"ids": ["missing"]}).status_code, 409)


if __name__ == "__main__":
    unittest.main()
