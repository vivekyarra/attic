"""Single-owner auth: a token generated at first boot, exchanged for a signed session cookie."""

import hashlib
import hmac
import logging
import os
import secrets
import time
from pathlib import Path

LOG = logging.getLogger("attic")
COOKIE = "attic_session"
SESSION_S = 7 * 24 * 3600


class OwnerAuth:
    def __init__(self, root: Path):
        self.root = root
        digest_path = root / "owner_token.sha256"
        key_path = root / "session.key"
        if not digest_path.exists():
            token = os.environ.pop("ATTIC_OWNER_TOKEN", None) or secrets.token_urlsafe(24)
            self._write(digest_path, hashlib.sha256(token.encode()).hexdigest())
            # Shown once, in the service log, as the spec requires. Never stored in clear.
            print(f"ATTIC owner token (shown once): {token}", flush=True)
        if not key_path.exists():
            self._write(key_path, secrets.token_hex(32))
        self.digest = digest_path.read_text().strip()
        self.key = bytes.fromhex(key_path.read_text().strip())

    @staticmethod
    def _write(path, value):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(value)

    def check_token(self, token):
        return isinstance(token, str) and hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), self.digest)

    def issue(self):
        expires = str(int(time.time()) + SESSION_S)
        return expires + "." + hmac.new(self.key, expires.encode(), "sha256").hexdigest()

    def check_session(self, value):
        try:
            expires, signature = str(value).split(".", 1)
            good = hmac.compare_digest(signature, hmac.new(self.key, expires.encode(), "sha256").hexdigest())
            return good and int(expires) > time.time()
        except (ValueError, TypeError):
            return False

    def is_owner(self, request):
        header = request.headers.get("authorization", "")
        if header.lower().startswith("bearer ") and self.check_token(header[7:].strip()):
            return True
        return self.check_session(request.cookies.get(COOKIE, ""))
