"""
Downloads an English speech model so the assistant can understand you
without internet. Run it once:

    python download_model.py           small model, about 39 MB (default)
    python download_model.py --large   larger model, about 125 MB, fewer mistakes

Models come from the Vosk project: https://alphacephei.com/vosk/models
The model is unpacked into a "model" folder next to assistant.py.
"""

import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

MODELS = {
    "small": "vosk-model-small-en-us-0.15",
    "large": "vosk-model-en-us-0.22-lgraph",
}
BASE_URL = "https://alphacephei.com/vosk/models/"
HERE = Path(__file__).resolve().parent
TARGET = HERE / "model"


def progress(blocks, block_size, total):
    if total > 0:
        done = min(blocks * block_size, total)
        print(f"\r  {done / 1e6:5.1f} / {total / 1e6:.1f} MB", end="", flush=True)


def main():
    name = MODELS["large" if "--large" in sys.argv else "small"]
    if TARGET.exists():
        answer = input(f'A "model" folder already exists. Replace it with {name}? [y/N] ')
        if answer.strip().lower() != "y":
            print("Nothing changed.")
            return
    zip_path = HERE / f"{name}.zip"
    url = BASE_URL + f"{name}.zip"
    print(f"Downloading {url}")
    urllib.request.urlretrieve(url, zip_path, progress)
    print("\nUnpacking...")
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(HERE)
    if TARGET.exists():
        shutil.rmtree(TARGET)
    (HERE / name).rename(TARGET)
    zip_path.unlink()
    print(f'Done. Offline speech model is in "{TARGET.name}". Restart the assistant.')


if __name__ == "__main__":
    main()
