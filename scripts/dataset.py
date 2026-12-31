"""Fetch only the pinned public Olist snapshot. No account credentials required."""

import hashlib
import shutil
import urllib.request
import zipfile
from pathlib import Path

SHA = "967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784"
URL = "https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce"


def fetch():
    raw = Path("data/raw")
    raw.mkdir(exist_ok=True, parents=True)
    archive = raw / "olist.zip"
    if not archive.exists():
        with urllib.request.urlopen(URL, timeout=120) as response, archive.open("wb") as out:
            shutil.copyfileobj(response, out)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA:
            raise ValueError("Unexpected dataset version. Check the Kaggle release before importing.")
    with zipfile.ZipFile(archive) as bundle:
        for name in bundle.namelist():
            if Path(name).name == name and name.endswith(".csv"):
                bundle.extract(name, raw)


if __name__ == "__main__":
    fetch()
