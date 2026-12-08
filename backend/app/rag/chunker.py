"""Syntax-aware chunking for supported languages."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.rag.parser import parse_source


@dataclass
class CodeChunk:
    path: str
    symbol: str
    chunk_type: str
    content: str
    start_line: int
    end_line: int


def chunk_source_text(path: str, source: str, max_chars: int = 6000) -> list[CodeChunk]:
    if max_chars < 200:
        raise ValueError("max_chars must be at least 200")
    symbols, _ = parse_source(path, source)
    chunks: list[CodeChunk] = []
    for symbol in symbols:
        lines = symbol.source.strip().splitlines()
        if not lines:
            continue
        current: list[str] = []
        current_start = symbol.start_line
        current_size = 0
        part = 0
        for offset, line in enumerate(lines):
            if current and current_size + len(line) + 1 > max_chars:
                chunks.append(CodeChunk(
                    path=path,
                    symbol=symbol.name if part == 0 else f"{symbol.name}#part{part + 1}",
                    chunk_type=symbol.kind,
                    content="\n".join(current),
                    start_line=current_start,
                    end_line=current_start + len(current) - 1,
                ))
                part += 1
                current = []
                current_size = 0
                current_start = symbol.start_line + offset
            current.append(line)
            current_size += len(line) + 1
        if current:
            chunks.append(CodeChunk(
                path=path,
                symbol=symbol.name if part == 0 else f"{symbol.name}#part{part + 1}",
                chunk_type=symbol.kind,
                content="\n".join(current),
                start_line=current_start,
                end_line=current_start + len(current) - 1,
            ))
    if not chunks and source.strip():
        lines = source[:max_chars].splitlines()
        chunks.append(CodeChunk(
            path=path,
            symbol="<module>",
            chunk_type="module",
            content=source[:max_chars],
            start_line=1,
            end_line=max(1, len(lines)),
        ))
    return chunks


def chunk_python_file(path: str | Path, max_chars: int = 6000) -> list[CodeChunk]:
    file_path = Path(path)
    return chunk_source_text(str(file_path), file_path.read_text(encoding="utf-8"), max_chars)
