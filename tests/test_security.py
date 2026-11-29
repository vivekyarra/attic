import pytest

from attic.clients import sprites
from attic.keyscan import scan


def test_keyscan_finds_planted_secret_without_value(tmp_path):
    secret = "sk-ant-" + "A1b2C3d4" * 5
    (tmp_path / "config.py").write_text(f'ANTHROPIC = "{secret}"\n')
    report = scan([tmp_path])
    assert report["findings"] and report["findings"][0]["rule"] == "anthropic-key"
    assert secret not in str(report)


def test_keyscan_respects_exclusion(tmp_path):
    token = tmp_path / "sprites_token"
    token.write_text('token = "' + "Zx9qL2mP7vR4tK8wN3bY6cH1jF5dS0gA" + '"')
    assert scan([tmp_path])["findings"]
    assert scan([tmp_path], exclude=[token])["findings"] == []


class RecordedClient(sprites.SpriteClient):
    def __init__(self, payload):
        self.payload = payload

    def _request(self, *args, **kwargs):
        return self.payload


def test_exec_success_needs_exit_frame():
    assert RecordedClient(b"\x01hello\x03\x00")._exec("attic-shelf-office", ["true"]) == b"\x01hello"


def test_exec_http_200_with_nonzero_exit_is_failure():
    with pytest.raises(sprites.SpriteError, match="code 2"):
        RecordedClient(b"\x02boom\x03\x02")._exec("attic-shelf-office", ["false"])
    with pytest.raises(sprites.SpriteError, match="exit frame"):
        RecordedClient(b"\x01partial output")._exec("attic-shelf-office", ["true"])


def test_workbench_names_are_restricted():
    with pytest.raises(sprites.SpriteError):
        sprites._name("prod-database")
