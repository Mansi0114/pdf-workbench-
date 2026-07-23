from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename


@dataclass
class DocumentRecord:
    document_id: str
    original_name: str
    path: str
    size_bytes: int

    def to_dict(self) -> dict:
        return {
            "documentId": self.document_id,
            "fileName": self.original_name,
            "sizeBytes": self.size_bytes,
        }


class DocumentStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._records: dict[str, DocumentRecord] = {}

    def save(self, file: FileStorage) -> DocumentRecord:
        safe_name = secure_filename(file.filename or "document.pdf")
        if not safe_name.lower().endswith(".pdf"):
            raise ValueError("Only PDF uploads are supported.")

        document_id = uuid4().hex
        destination = self.root / f"{document_id}-{safe_name}"
        file.stream.seek(0)
        file.save(destination)

        record = DocumentRecord(
            document_id=document_id,
            original_name=safe_name,
            path=str(destination),
            size_bytes=destination.stat().st_size,
        )
        self._records[document_id] = record
        return record

    def get(self, document_id: str | None) -> DocumentRecord | None:
        if not document_id:
            return None

        record = self._records.get(document_id)
        if not record:
            return None

        if not Path(record.path).exists():
            self._records.pop(document_id, None)
            return None

        return record

    def update_current_file(self, document_id: str, path: str) -> DocumentRecord | None:
        record = self.get(document_id)
        if not record:
            return None

        file_path = Path(path)
        record.path = str(file_path)
        record.size_bytes = file_path.stat().st_size
        return record
