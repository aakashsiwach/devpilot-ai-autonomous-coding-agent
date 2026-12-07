"""Incremental, read-only GitHub source indexing into PostgreSQL + pgvector."""
from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db_models import CodeChunkRecord, CodeFileRecord, RepositoryRecord
from app.integrations.github_source import GitHubRepositorySource, parse_github_url
from app.rag.chunker import CodeChunk, chunk_python_file
from app.rag.embeddings import EmbeddingService
from app.rag.file_policy import should_index_path


class RepositoryIndexer:
    def __init__(
        self,
        session: Session,
        source: GitHubRepositorySource | None = None,
        embedder: EmbeddingService | None = None,
    ) -> None:
        self.session = session
        self.source = source or GitHubRepositorySource(
            token=settings.github_token,
        )
        self.embedder = embedder

    def index(self, repository_id: str, clone_url: str, branch: str = "main") -> dict:
        repo_uuid = UUID(repository_id)
        repository_name = parse_github_url(clone_url)
        record = self.session.get(RepositoryRecord, repo_uuid)
        if record is None:
            record = RepositoryRecord(
                id=repo_uuid,
                name=repository_name.split("/", 1)[1],
                clone_url=f"https://github.com/{repository_name}",
                default_branch=branch,
            )
            self.session.add(record)
            self.session.flush()
        record.index_status = "indexing"
        record.index_error = None
        self.session.commit()

        try:
            return self._index_snapshot(record, repository_name, branch)
        except Exception as exc:
            self.session.rollback()
            failed = self.session.get(RepositoryRecord, repo_uuid)
            if failed is not None:
                failed.index_status = "failed"
                failed.index_error = str(exc)[:2000]
                self.session.commit()
            raise
        finally:
            self.source.close()

    def _index_snapshot(self, record: RepositoryRecord, repository_name: str, branch: str) -> dict:
        snapshot = self.source.get_snapshot(repository_name, branch)
        candidates = [
            item for item in snapshot.files
            if should_index_path(
                item.path,
                item.size,
                max_file_bytes=settings.index_max_file_bytes,
            )
        ]
        if len(candidates) > settings.index_max_files:
            raise ValueError(
                f"Repository has {len(candidates)} eligible Python files; "
                f"limit is {settings.index_max_files}"
            )

        embedder = self.embedder or EmbeddingService()
        existing_rows = self.session.scalars(
            select(CodeFileRecord).where(CodeFileRecord.repository_id == record.id)
        ).all()
        existing = {row.path: row for row in existing_rows}
        candidate_paths = {item.path for item in candidates}
        pending: list[tuple[CodeFileRecord, CodeChunk]] = []
        changed_files = 0
        unchanged_files = 0
        indexed_chunks = 0

        with tempfile.TemporaryDirectory(prefix="devpilot-index-") as temp_dir:
            root = Path(temp_dir).resolve()
            for item in candidates:
                raw = self.source.read_blob(
                    repository_name,
                    item.sha,
                    max_bytes=settings.index_max_file_bytes,
                )
                try:
                    source_text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    continue
                if "\x00" in source_text:
                    continue
                checksum = hashlib.sha256(raw).hexdigest()
                file_record = existing.get(item.path)
                if file_record is not None and file_record.checksum == checksum:
                    unchanged_files += 1
                    continue

                if file_record is None:
                    file_record = CodeFileRecord(
                        repository_id=record.id,
                        path=item.path,
                        language="python",
                        checksum=checksum,
                    )
                    self.session.add(file_record)
                    self.session.flush()
                else:
                    self.session.execute(
                        delete(CodeChunkRecord).where(CodeChunkRecord.file_id == file_record.id)
                    )
                    file_record.checksum = checksum
                    file_record.language = "python"

                local_path = (root / item.path).resolve()
                if root not in local_path.parents:
                    raise ValueError("Repository path escaped the indexing workspace")
                local_path.parent.mkdir(parents=True, exist_ok=True)
                local_path.write_text(source_text, encoding="utf-8")
                chunks = chunk_python_file(local_path, max_chars=6000)
                if not chunks and source_text.strip():
                    lines = source_text.splitlines()
                    chunks = [CodeChunk(
                        path=item.path,
                        symbol="<module>",
                        chunk_type="module",
                        content=source_text[:6000],
                        start_line=1,
                        end_line=min(len(lines), max(1, source_text[:6000].count("\n") + 1)),
                    )]
                for chunk in chunks:
                    chunk.path = item.path
                    pending.append((file_record, chunk))
                changed_files += 1

            # Remove files deleted or made ineligible in the current full repository snapshot.
            for path, old_record in existing.items():
                if path not in candidate_paths:
                    self.session.execute(
                        delete(CodeChunkRecord).where(CodeChunkRecord.file_id == old_record.id)
                    )
                    self.session.delete(old_record)

        # Generate embeddings in bounded batches; verify the database's fixed 1536 dimensions.
        for offset in range(0, len(pending), 64):
            batch = pending[offset:offset + 64]
            vectors = embedder.embed_documents([chunk.content for _, chunk in batch])
            if len(vectors) != len(batch) or any(len(vector) != 1536 for vector in vectors):
                raise ValueError("Embedding output does not match the configured VECTOR(1536) schema")
            for (file_record, chunk), vector in zip(batch, vectors, strict=True):
                self.session.add(CodeChunkRecord(
                    file_id=file_record.id,
                    symbol=chunk.symbol,
                    chunk_type=chunk.chunk_type,
                    content=chunk.content,
                    start_line=chunk.start_line,
                    end_line=chunk.end_line,
                    embedding=vector,
                    meta_data={"path": chunk.path, "language": "python"},
                ))
                indexed_chunks += 1

        record.indexed_commit_sha = snapshot.commit_sha
        record.index_status = "indexed"
        record.index_error = None
        record.indexed_file_count = len(candidates)
        record.indexed_chunk_count = indexed_chunks + self._unchanged_chunk_count(record.id, existing, candidates)
        self.session.commit()
        return {
            "repository": repository_name,
            "commit_sha": snapshot.commit_sha,
            "files_seen": len(candidates),
            "files_changed": changed_files,
            "files_unchanged": unchanged_files,
            "chunks_created": indexed_chunks,
            "indexed_chunks_total": record.indexed_chunk_count,
        }

    def _unchanged_chunk_count(self, repository_id: UUID, existing: dict, candidates: list) -> int:
        unchanged_paths = set(existing)
        candidate_paths = {item.path for item in candidates}
        keep_ids = [
            row.id for path, row in existing.items()
            if path in unchanged_paths & candidate_paths
        ]
        if not keep_ids:
            return 0
        from sqlalchemy import func
        return int(self.session.scalar(
            select(func.count(CodeChunkRecord.id)).where(CodeChunkRecord.file_id.in_(keep_ids))
        ) or 0)
