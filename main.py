import os
import sys
import tempfile
from pathlib import Path

from catalog_app import create_app

app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("MOODIFY_PORT", "5000"))
    if sys.argv[1:] == ["--demo"]:
        with tempfile.TemporaryDirectory(prefix="moodify-demo-") as directory:
            demo = create_app(Path(directory) / "library.sqlite3", demo=True)
            fixture = Path(__file__).with_name("demo")
            with demo.test_client() as client:
                for endpoint, pattern in [("import", ["YourLibrary.json", "Playlist1.json"]),
                                          ("history", ["Streaming_History_Audio_demo.json"])]:
                    response = client.post(
                        f"/api/{endpoint}", headers={"X-Moodify": "1"},
                        data={"files": [((fixture / name).open("rb"), name) for name in pattern]},
                    )
                    if response.status_code != 200:
                        raise RuntimeError(response.json)
                client.post("/api/tags", json={"ids": ["spotify:track:DEMO000000000000000001",
                                                      "spotify:track:DEMO000000000000000002"],
                                              "genres": ["Jazz"], "language": "Instrumental", "moods": ["Calme"]})
            demo.run(host="127.0.0.1", port=port)
    else:
        app.run(host=os.getenv("MOODIFY_HOST", "127.0.0.1"), port=port)
