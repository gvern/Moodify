import os

from catalog_app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host=os.getenv("MOODIFY_HOST", "127.0.0.1"), port=int(os.getenv("MOODIFY_PORT", "5000")))
