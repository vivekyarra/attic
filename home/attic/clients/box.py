"""Bounded owner-only Box intake via a dynamically discovered Fly connector."""

from collections import deque
from dataclasses import dataclass
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request

from .gateway import GATEWAY, open_request


MAX_FILE_BYTES = 12 * 1024 * 1024
MAX_PAGES = 50
MAX_DEPTH = 10
MAX_ENTRIES_BODY = 1024 * 1024
BOX_ID = re.compile(r"[0-9]{1,24}")


class BoxError(RuntimeError):
    pass


@dataclass(frozen=True)
class BoxFile:
    id: str
    name: str
    size: int | None
    folder_id: str


def _checked_id(value):
    value = str(value)
    if not BOX_ID.fullmatch(value):
        raise BoxError("Box IDs contain only decimal digits.")
    return value


class BoxClient:
    def __init__(self, connection):
        if connection.provider != "box" or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", connection.connection_id):
            raise BoxError("The selected connector is not a valid Box connection.")
        self.base_url = f"{GATEWAY}/box/{connection.connection_id}"

    @classmethod
    def from_discovery(cls, discovery):
        matches = [connection for connection in discovery.connections if connection.provider == "box"]
        if not matches:
            raise BoxError("The Home Sprite has no discovered Box connection.")
        if len(matches) != 1:
            raise BoxError("Grant the Home Sprite access to just one Box connection before intake.")
        return cls(matches[0])

    def _get(self, path, query=None, *, timeout=20):
        url = f"{self.base_url}/{path}"
        if query:
            url += "?" + urlencode(query)
        try:
            return open_request(Request(url), timeout=timeout)
        except HTTPError as exc:
            if 300 <= exc.code < 400:
                raise BoxError("Box returned an external download redirect through the gateway.") from None
            raise BoxError(f"Box gateway returned HTTP {exc.code}.") from None
        except (URLError, OSError):
            raise BoxError("The Box gateway request timed out or was unavailable.") from None

    def iter_files(self, folder_id, *, max_files=25):
        """Traverse folders breadth-first and stop at max_files."""
        if not 1 <= max_files <= 100:
            raise BoxError("Intake accepts a limit between 1 and 100 files.")

        folders = deque([(_checked_id(folder_id), 0)])
        seen_folders = set()
        seen_files = set()
        pages = 0

        while folders and len(seen_files) < max_files:
            folder, depth = folders.popleft()
            if folder in seen_folders:
                continue
            seen_folders.add(folder)
            query = {"fields": "id,type,name,size", "limit": 100, "usemarker": "true"}
            seen_markers = set()

            while len(seen_files) < max_files:
                if pages >= MAX_PAGES:
                    raise BoxError("Box intake exceeded its folder-page budget.")
                pages += 1
                try:
                    with self._get(f"2.0/folders/{folder}/items", query) as response:
                        raw = response.read(MAX_ENTRIES_BODY + 1)
                    if len(raw) > MAX_ENTRIES_BODY:
                        raise ValueError
                    page = json.loads(raw)
                    if not isinstance(page, dict) or not isinstance(page.get("entries"), list):
                        raise ValueError
                except (ValueError, OSError):
                    raise BoxError("Box returned an unreadable folder page.") from None

                for entry in page["entries"]:
                    if not isinstance(entry, dict) or entry.get("type") not in {"file", "folder"}:
                        continue
                    identifier = _checked_id(entry.get("id"))
                    if entry["type"] == "folder":
                        if depth < MAX_DEPTH:
                            folders.append((identifier, depth + 1))
                        continue
                    if identifier in seen_files:
                        continue
                    seen_files.add(identifier)
                    name = entry.get("name")
                    size = entry.get("size")
                    yield BoxFile(
                        identifier, name if isinstance(name, str) and name else f"Box file {identifier}",
                        size if type(size) is int and size >= 0 else None, folder,
                    )
                    if len(seen_files) >= max_files:
                        return

                marker = page.get("next_marker")
                if not marker:
                    break
                if not isinstance(marker, str) or len(marker) > 4096 or marker in seen_markers:
                    raise BoxError("Box returned an invalid pagination marker.")
                seen_markers.add(marker)
                query["marker"] = marker

    def download(self, file_id, destination, *, max_bytes=MAX_FILE_BYTES):
        """Write a complete bounded download atomically; retain existing files on failure."""
        if not 1 <= max_bytes <= MAX_FILE_BYTES:
            raise BoxError(f"Box downloads are limited to {MAX_FILE_BYTES} bytes per file.")
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with self._get(f"2.0/files/{_checked_id(file_id)}/content", timeout=30) as response:
                length = response.headers.get("Content-Length")
                if length and int(length) > max_bytes:
                    raise BoxError("The Box file is larger than the intake limit.")
                with NamedTemporaryFile(dir=destination.parent, delete=False) as output:
                    temporary = Path(output.name)
                    total = 0
                    while chunk := response.read(min(65_536, max_bytes - total + 1)):
                        total += len(chunk)
                        if total > max_bytes:
                            raise BoxError("The Box file is larger than the intake limit.")
                        output.write(chunk)
                if length and total != int(length):
                    raise BoxError("The Box download ended before all bytes arrived.")
            temporary.replace(destination)
            return total
        except (ValueError, OSError):
            raise BoxError("Could not finish the Box download.") from None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

