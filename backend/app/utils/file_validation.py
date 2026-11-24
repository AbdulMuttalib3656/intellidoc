"""
File validation and secure storage-name generation.

Security notes:
- We validate extension AND actual content (magic bytes) so a renamed .exe
  can't sneak in as "report.pdf".
- We generate a random UUID-based storage filename so user-controlled
  filenames never touch the filesystem path directly (prevents path
  traversal and overwrite attacks).
- We enforce a max upload size to prevent disk-exhaustion DoS.
"""
import re
import uuid
from dataclasses import dataclass

from fastapi import UploadFile

from app.core.config import settings

# Magic byte signatures for the file types we accept.
_MAGIC_SIGNATURES: dict[str, list[bytes]] = {
    "pdf": [b"%PDF-"],
    "xlsx": [b"PK\x03\x04"],  # xlsx is a zip archive
    "xls": [b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"],  # legacy OLE compound file
    "csv": [],  # plain text, no reliable magic bytes — validated by extension + parse attempt
}

_UNSAFE_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9_.\-]")


@dataclass
class ValidationResult:
    is_valid: bool
    reason: str | None = None
    extension: str | None = None


def get_extension(filename: str) -> str:
    if "." not in filename:
        return ""
    return filename.rsplit(".", 1)[-1].lower()


def sanitize_display_filename(filename: str) -> str:
    """Strip path components and dangerous characters, but keep it human-readable."""
    base = filename.replace("\\", "/").split("/")[-1]
    base = _UNSAFE_FILENAME_CHARS.sub("_", base)
    return base[:255] if base else "unnamed_file"


async def validate_upload(file: UploadFile) -> ValidationResult:
    """Validate extension, size, and magic bytes. Reads + resets the file pointer."""
    ext = get_extension(file.filename or "")
    if ext not in settings.allowed_extensions_list:
        return ValidationResult(False, f"File type '.{ext}' is not allowed. Allowed: {', '.join(settings.allowed_extensions_list)}", ext)

    contents = await file.read()
    size_mb = len(contents) / (1024 * 1024)
    if size_mb > settings.MAX_UPLOAD_SIZE_MB:
        await file.seek(0)
        return ValidationResult(False, f"File exceeds max size of {settings.MAX_UPLOAD_SIZE_MB}MB", ext)

    if len(contents) == 0:
        await file.seek(0)
        return ValidationResult(False, "File is empty", ext)

    signatures = _MAGIC_SIGNATURES.get(ext, [])
    if signatures and not any(contents.startswith(sig) for sig in signatures):
        await file.seek(0)
        return ValidationResult(False, f"File content does not match expected format for .{ext}", ext)

    await file.seek(0)
    return ValidationResult(True, None, ext)


def generate_storage_filename(extension: str) -> str:
    return f"{uuid.uuid4().hex}.{extension}"
