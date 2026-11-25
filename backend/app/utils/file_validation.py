"""
Upload validation and storage.

- extension allow-list AND magic-byte check, so a renamed .exe isn't a "pdf"
- streamed to disk in 1 MB pieces with a hard size cap (never the whole file in RAM)
- stored under a random name; the user's filename never touches the filesystem
"""
import os
import re
import uuid
from dataclasses import dataclass

from fastapi import UploadFile

from app.core.config import settings

_MAGIC: dict[str, list[bytes]] = {
    "pdf": [b"%PDF-"],
    "xlsx": [b"PK\x03\x04"],
    "xls": [b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"],
    "csv": [],
}
_UNSAFE = re.compile(r"[^\w.\- ()]", re.UNICODE)
_CHUNK = 1024 * 1024


@dataclass
class StoredUpload:
    ok: bool
    reason: str | None = None
    extension: str | None = None
    path: str | None = None
    stored_name: str | None = None
    size: int = 0


def get_extension(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def sanitize_display_filename(filename: str) -> str:
    base = filename.replace("\\", "/").split("/")[-1].strip()
    base = _UNSAFE.sub("_", base).strip(". ")
    return base[:255] or "unnamed_file"


def generate_storage_filename(extension: str) -> str:
    return f"{uuid.uuid4().hex}.{extension}"


def _looks_like_text(head: bytes) -> bool:
    if b"\x00" in head:
        return False
    for enc in ("utf-8", "cp1252"):
        try:
            head.decode(enc)
            return True
        except UnicodeDecodeError:
            continue
    return False


async def save_upload(file: UploadFile) -> StoredUpload:
    ext = get_extension(file.filename or "")
    allowed = settings.allowed_extensions_list
    if ext not in allowed:
        return StoredUpload(False, f"'.{ext or '?'}' files aren't supported. Allowed: {', '.join(allowed)}.", ext)

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    stored_name = generate_storage_filename(ext)
    path = os.path.join(settings.UPLOAD_DIR, stored_name)

    size = 0
    first = True
    try:
        with open(path, "wb") as out:
            while True:
                piece = await file.read(_CHUNK)
                if not piece:
                    break
                if first:
                    first = False
                    sigs = _MAGIC.get(ext, [])
                    if sigs and not any(piece.startswith(s) for s in sigs):
                        raise _Reject(f"The file content doesn't look like a real .{ext} file.")
                    if ext == "csv" and not _looks_like_text(piece[:8192]):
                        raise _Reject("This CSV contains binary data.")
                size += len(piece)
                if size > max_bytes:
                    raise _Reject(f"File is larger than {settings.MAX_UPLOAD_SIZE_MB} MB.")
                out.write(piece)
    except _Reject as rej:
        _silent_remove(path)
        return StoredUpload(False, str(rej), ext)
    except OSError:
        _silent_remove(path)
        raise

    if size == 0:
        _silent_remove(path)
        return StoredUpload(False, "File is empty.", ext)
    return StoredUpload(True, None, ext, path, stored_name, size)


class _Reject(Exception):
    pass


def _silent_remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass
