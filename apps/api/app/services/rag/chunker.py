from dataclasses import dataclass
from .extractor import ExtractedSegment


@dataclass(slots=True)
class TextChunk:
    chunk_index: int
    content: str
    page_number: int | None = None


def chunk_segments(
    segments: list[ExtractedSegment],
    *,
    chunk_size: int = 900,
    overlap: int = 150,
) -> list[TextChunk]:
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")

    chunks: list[TextChunk] = []
    index = 0
    for segment in segments:
        text = segment.text.strip()
        if not text:
            continue

        start = 0
        length = len(text)
        while start < length:
            end = min(start + chunk_size, length)
            if end < length:
                # Prefer breaking at a paragraph or sentence boundary
                para = text.rfind("\n\n", start + chunk_size // 2, end)
                sentence = text.rfind(". ", start + chunk_size // 2, end)
                space = text.rfind(" ", start + chunk_size // 2, end)
                if para != -1:
                    end = para
                elif sentence != -1:
                    end = sentence + 1
                elif space != -1:
                    end = space

            piece = text[start:end].strip()
            if piece:
                chunks.append(TextChunk(chunk_index=index, content=piece, page_number=segment.page_number))
                index += 1

            if end >= length:
                break
            next_start = max(end - overlap, start + 1)
            start = next_start

    return chunks
