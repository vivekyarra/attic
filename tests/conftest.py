import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "home")]
os.environ.setdefault("ATTIC_DATA_DIR", tempfile.mkdtemp(prefix="attic-test-default-"))
os.environ["ATTIC_GATEWAY"] = "off"

import pytest  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def corpus():
    if not (ROOT / "corpus" / "MANIFEST.csv").is_file():
        sys.path.insert(0, str(ROOT / "corpus"))
        import build_corpus
        build_corpus.build()


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ATTIC_OWNER_TOKEN", "test-owner-token")
    monkeypatch.setenv("ATTIC_DEMO_PER_MINUTE", "1000")
    monkeypatch.setenv("ATTIC_DEMO_PER_HOUR", "1000")
    from attic.server import create_app
    return create_app(tmp_path / "data", start_worker=False)


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient
    return TestClient(app)
