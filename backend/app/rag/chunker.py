"""Syntax-aware Python chunking that preserves symbol boundaries."""
from dataclasses import dataclass
from pathlib import Path

from app.rag.parser import parse_python_file


@dataclass
class CodeChunk:
    path: str
    symbol: str
    chunk_type: str
    content: str
    start_line: int
    end_line: int


def chunk_python_file(path: str | Path, max_chars: int = 6000) -> list[CodeChunk]:
    if max_chars < 200:
        raise ValueError("max_chars must be at least 200")
    file_path = Path(path)
    symbols = parse_python_file(file_path)
    chunks: list[CodeChunk] = []
    for symbol in symbols:
        source = symbol.source.strip()
        if not source:
            continue
        # A large method is split by lines while retaining the originating symbol name.
        lines = source.splitlines()
        current: list[str] = []
        current_start = symbol.start_line
        current_size = 0
        chunk_index = 0
        for offset, line in enumerate(lines):
            if current and current_size + len(line) + 1 > max_chars:
                chunks.append(CodeChunk(
                    path=str(file_path),
                    symbol=symbol.name if chunk_index == 0 else f"{symbol.name}#part{chunk_index + 1}",
                    chunk_type=symbol.kind,
                    content="\n".join(current),
                    start_line=current_start,
                    end_line=current_start + len(current) - 1,
                ))
                chunk_index += 1
                current = []
                current_size = 0
                current_start = symbol.start_line + offset
            current.append(line)
            current_size += len(line) + 1
        if current:
            chunks.append(CodeChunk(
                path=str(file_path),
                symbol=symbol.name if chunk_index == 0 else f"{symbol.name}#part{chunk_index + 1}",
                chunk_type=symbol.kind,
                content="\n".join(current),
                start_line=current_start,
                end_line=current_start + len(current) - 1,
            ))
    return chunks
