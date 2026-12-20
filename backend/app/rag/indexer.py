"""Incremental, read-only GitHub source indexing into PostgreSQL + pgvector."""
from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db_models import (
    CodeChunkRecord, CodeFileRecord, CodeRelationshipRecord, CodeSymbolRecord, RepositoryRecord,
)
from app.integrations.github_source import GitHubRepositorySource, parse_github_url
from app.integrations.github_app import get_github_token
from app.rag.chunker import CodeChunk, chunk_source_text
from app.rag.parser import CodeReference, CodeSymbol, detect_language, parse_source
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
        self.source = source
        self.embedder = embedder

    def index(self, repository_id: str, clone_url: str, branch: str = "main") -> dict:
        repo_uuid = UUID(repository_id)
        repository_name = parse_github_url(clone_url)
        if self.source is None:
            self.source = GitHubRepositorySource(token=get_github_token(repository_name, access="read"))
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
                f"Repository has {len(candidates)} eligible source files; "
                f"limit is {settings.index_max_files}"
            )

        existing_rows = self.session.scalars(
            select(CodeFileRecord).where(CodeFileRecord.repository_id == record.id)
        ).all()
        existing = {row.path: row for row in existing_rows}
        candidate_paths = {item.path for item in candidates}
        unchanged_paths: set[str] = set()
        pending: list[tuple[CodeFileRecord, CodeChunk]] = []
        changed_files = 0
        skipped_invalid_files = 0
        indexed_chunks = 0
        parsed_sources: dict[str, tuple[list[CodeSymbol], list[CodeReference]]] = {}
        source_line_counts: dict[str, int] = {}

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
                    skipped_invalid_files += 1
                    self._remove_existing_file(existing.get(item.path))
                    continue
                if "\x00" in source_text:
                    skipped_invalid_files += 1
                    self._remove_existing_file(existing.get(item.path))
                    continue
                parsed_sources[item.path] = parse_source(item.path, source_text)
                source_line_counts[item.path] = max(1, len(source_text.splitlines()))
                checksum = hashlib.sha256(raw).hexdigest()
                language = detect_language(item.path)
                if language is None:
                    skipped_invalid_files += 1
                    self._remove_existing_file(existing.get(item.path))
                    continue
                file_record = existing.get(item.path)
                if file_record is not None and file_record.checksum == checksum:
                    unchanged_paths.add(item.path)
                    continue

                if file_record is None:
                    file_record = CodeFileRecord(
                        repository_id=record.id,
                        path=item.path,
                        language=language,
                        checksum=checksum,
                    )
                    self.session.add(file_record)
                    self.session.flush()
                else:
                    self.session.execute(
                        delete(CodeChunkRecord).where(CodeChunkRecord.file_id == file_record.id)
                    )
                    file_record.checksum = checksum
                    file_record.language = language

                local_path = (root / item.path).resolve()
                if root not in local_path.parents:
                    raise ValueError("Repository path escaped the indexing workspace")
                local_path.parent.mkdir(parents=True, exist_ok=True)
                local_path.write_text(source_text, encoding="utf-8")
                chunks = chunk_source_text(item.path, source_text, max_chars=6000)
                for chunk in chunks:
                    chunk.path = item.path
                    pending.append((file_record, chunk))
                changed_files += 1

            for path, old_record in existing.items():
                if path not in candidate_paths:
                    self._remove_existing_file(old_record)

        # Rebuild syntax-level symbols and relationships from the pinned snapshot.
        # Embeddings remain incremental; graph data is refreshed as a repository-wide
        # pass so edges from unchanged files can resolve to newly changed definitions.
        self.session.execute(
            delete(CodeRelationshipRecord).where(CodeRelationshipRecord.repository_id == record.id)
        )
        self.session.execute(
            delete(CodeSymbolRecord).where(CodeSymbolRecord.repository_id == record.id)
        )
        symbol_records_by_path: dict[str, list[CodeSymbolRecord]] = {}
        for path, (symbols, _) in parsed_sources.items():
            definitions = symbols or [CodeSymbol(
                name=Path(path).stem,
                kind="module",
                start_line=1,
                end_line=source_line_counts.get(path, 1),
                source="",
            )]
            file_record = self.session.scalar(select(CodeFileRecord).where(
                CodeFileRecord.repository_id == record.id,
                CodeFileRecord.path == path,
            ))
            if file_record is None:
                continue
            rows: list[CodeSymbolRecord] = []
            for symbol in definitions:
                row = CodeSymbolRecord(
                    repository_id=record.id,
                    file_id=file_record.id,
                    name=symbol.name[:512],
                    qualified_name=f"{path}::{symbol.name}@{symbol.start_line}",
                    kind=symbol.kind,
                    start_line=symbol.start_line,
                    end_line=symbol.end_line,
                    signature=symbol.source.splitlines()[0][:2000] if symbol.source else None,
                    meta_data={"path": path, "language": detect_language(path)},
                )
                self.session.add(row)
                rows.append(row)
            symbol_records_by_path[path] = rows
        self.session.flush()

        symbols_by_name: dict[str, list[CodeSymbolRecord]] = {}
        module_by_path: dict[str, CodeSymbolRecord] = {}
        for path, rows in symbol_records_by_path.items():
            for row in rows:
                symbols_by_name.setdefault(row.name, []).append(row)
                if row.kind == "module":
                    module_by_path[path] = row

        relationships_created = 0
        candidate_paths = set(parsed_sources)
        for path, (_, references) in parsed_sources.items():
            source_rows = symbol_records_by_path.get(path, [])
            if not source_rows:
                continue
            for reference in references[:5000]:
                owner = max(
                    (item for item in source_rows if item.start_line <= reference.line),
                    key=lambda item: item.start_line,
                    default=source_rows[0],
                )
                target_id = None
                target_path = self._resolve_import_path(path, reference.name, candidate_paths)
                if reference.kind == "import" and target_path:
                    target_rows = symbol_records_by_path.get(target_path, [])
                    target_module = module_by_path.get(target_path)
                    target_symbol = target_module or (target_rows[0] if target_rows else None)
                    target_id = target_symbol.id if target_symbol else None
                elif reference.kind == "call":
                    leaf = reference.name.split(".")[-1].split("(")[0]
                    matches = symbols_by_name.get(leaf, [])
                    if len(matches) == 1:
                        target_id = matches[0].id
                self.session.add(CodeRelationshipRecord(
                    repository_id=record.id,
                    source_symbol_id=owner.id,
                    target_symbol_id=target_id,
                    relation_type=reference.kind,
                    target_name=reference.name[:2000],
                    evidence_line=reference.line,
                    meta_data={"source_path": path, "target_path": target_path},
                ))
                relationships_created += 1

        if pending:
            embedder = self.embedder or EmbeddingService()
            for offset in range(0, len(pending), 64):
                batch = pending[offset:offset + 64]
                vectors = embedder.embed_documents([chunk.content for _, chunk in batch])
                if len(vectors) != len(batch) or any(len(vector) != 1536 for vector in vectors):
                    raise ValueError(
                        "Embedding output does not match the configured VECTOR(1536) schema"
                    )
                for (file_record, chunk), vector in zip(batch, vectors, strict=True):
                    self.session.add(CodeChunkRecord(
                        file_id=file_record.id,
                        symbol=chunk.symbol,
                        chunk_type=chunk.chunk_type,
                        content=chunk.content,
                        start_line=chunk.start_line,
                        end_line=chunk.end_line,
                        embedding=vector,
                        meta_data={"path": chunk.path, "language": detect_language(chunk.path)},
                    ))
                    indexed_chunks += 1

        unchanged_file_ids = [
            existing[path].id for path in unchanged_paths if path in existing
        ]
        unchanged_chunks = int(self.session.scalar(
            select(func.count(CodeChunkRecord.id)).where(
                CodeChunkRecord.file_id.in_(unchanged_file_ids)
            )
        ) or 0) if unchanged_file_ids else 0
        file_count = int(self.session.scalar(
            select(func.count(CodeFileRecord.id)).where(
                CodeFileRecord.repository_id == record.id
            )
        ) or 0)
        record.indexed_commit_sha = snapshot.commit_sha
        record.index_status = "indexed"
        record.index_error = None
        record.indexed_file_count = file_count
        record.indexed_chunk_count = indexed_chunks + unchanged_chunks
        self.session.commit()
        return {
            "repository": repository_name,
            "commit_sha": snapshot.commit_sha,
            "files_seen": len(candidates),
            "files_changed": changed_files,
            "files_unchanged": len(unchanged_paths),
            "files_skipped_invalid": skipped_invalid_files,
            "chunks_created": indexed_chunks,
            "indexed_chunks_total": record.indexed_chunk_count,
            "symbols_indexed": sum(len(rows) for rows in symbol_records_by_path.values()),
            "relationships_indexed": relationships_created,
        }

    @staticmethod
    def _resolve_import_path(source_path: str, import_name: str, candidates: set[str]) -> str | None:
        value = import_name.strip().strip("'\\\"")
        if not value:
            return None
        normalized = value.replace("\\", "/").removeprefix("./")
        parent = str(Path(source_path).parent)
        bases = [normalized, normalized.replace(".", "/"), str(Path(parent, normalized))]
        suffixes = (".py", ".java", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".rb")
        for base in bases:
            clean = base.strip("/")
            for suffix in suffixes:
                candidate = clean if clean.endswith(suffix) else clean + suffix
                if candidate in candidates:
                    return candidate
                suffix_matches = [path for path in candidates if path.endswith("/" + candidate)]
                if len(suffix_matches) == 1:
                    return suffix_matches[0]
                index_candidate = clean + "/index" + suffix
                if index_candidate in candidates:
                    return index_candidate
        return None

    def _remove_existing_file(self, file_record: CodeFileRecord | None) -> None:
        if file_record is None:
            return
        self.session.execute(
            delete(CodeChunkRecord).where(CodeChunkRecord.file_id == file_record.id)
        )
        self.session.delete(file_record)
