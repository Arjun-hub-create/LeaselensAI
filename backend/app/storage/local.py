"""Document storage. The rest of the app talks to the DocumentStorage interface, not to the disk."""

import contextlib
import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Literal, Protocol

from app.core.config import settings

CHUNK_SIZE = 1024 * 1024
PDF_SIGNATURE = b"%PDF-"

RejectReason = Literal["empty", "too_large", "not_pdf"]


class UploadRejectedError(Exception):
    def __init__(self, reason: RejectReason) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class StoredFile:
    storage_key: str
    size_bytes: int
    sha256: str


class DocumentStorage(Protocol):
    def save_upload(
        self, workspace_id: uuid.UUID, document_id: uuid.UUID, stream: BinaryIO, max_bytes: int
    ) -> StoredFile: ...
    def read_bytes(self, storage_key: str) -> bytes: ...
    def delete_file(self, storage_key: str) -> None: ...


class LocalDocumentStorage:
    """Stores files on the local disk under generated paths. A user's file name is never used in a path."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _resolve(self, storage_key: str) -> Path:
        path = (self.root / storage_key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Storage key escapes the storage root.")
        return path

    def save_upload(
        self, workspace_id: uuid.UUID, document_id: uuid.UUID, stream: BinaryIO, max_bytes: int
    ) -> StoredFile:
        """Stream the upload to disk while counting its size and hashing it.

        Raises UploadRejectedError (and leaves nothing behind) if the file is empty,
        too large, or does not start with the PDF signature.
        """
        storage_key = f"uploads/{workspace_id}/{document_id}/original.pdf"
        destination = self._resolve(storage_key)
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = destination.with_name(destination.name + ".part")

        hasher = hashlib.sha256()
        header = bytearray()
        size = 0
        completed = False
        try:
            with partial.open("wb") as out:
                while chunk := stream.read(CHUNK_SIZE):
                    size += len(chunk)
                    if size > max_bytes:
                        raise UploadRejectedError("too_large")
                    if len(header) < len(PDF_SIGNATURE):
                        header += chunk[: len(PDF_SIGNATURE) - len(header)]
                    hasher.update(chunk)
                    out.write(chunk)
            if size == 0:
                raise UploadRejectedError("empty")
            if bytes(header) != PDF_SIGNATURE:
                raise UploadRejectedError("not_pdf")
            partial.replace(destination)
            completed = True
        finally:
            if not completed:
                partial.unlink(missing_ok=True)
                with contextlib.suppress(OSError):
                    destination.parent.rmdir()
        return StoredFile(storage_key=storage_key, size_bytes=size, sha256=hasher.hexdigest())
    def read_bytes(self, storage_key: str) -> bytes:
        """Read a stored file. Raises FileNotFoundError if it is gone."""
        return self._resolve(storage_key).read_bytes()
    def delete_file(self, storage_key: str) -> None:
        path = self._resolve(storage_key)
        path.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            path.parent.rmdir()


def get_storage() -> DocumentStorage:
    """FastAPI dependency. Tests replace this with a temporary folder."""
    return LocalDocumentStorage(Path(settings.storage_root))