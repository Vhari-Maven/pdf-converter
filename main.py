"""Convert Lease_Document.pdf to clean markdown for LLM consumption.

Uses word-level spatial extraction to properly associate filled-in form
values with their template labels, then cleans up PDF form artifacts.
"""

from __future__ import annotations

import re
import sys
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

import pymupdf

Y_TOLERANCE = 5  # max vertical distance (points) to consider words on the same line

# Word tuple from pymupdf: (x0, y0, x1, y1, text, block_no, line_no, word_no)
WordTuple = tuple[float, float, float, float, str, int, int, int]


def extract_page_text(page: pymupdf.Page) -> str:
    """Extract page text using word-level spatial reconstruction.

    PDF forms store template text and filled values in separate content
    streams. Default get_text() dumps them sequentially, losing the
    spatial relationship. This function extracts individual words with
    their bounding boxes, sorts by position, and reconstructs lines
    so that filled values appear next to their labels.
    """
    words: list[WordTuple] = page.get_text("words")  # type: ignore[assignment]
    if not words:
        return ""

    # Sort by vertical position (top to bottom), then horizontal (left to right)
    words_sorted = sorted(words, key=lambda w: (round(w[1], 1), w[0]))

    # Group words into lines based on y-coordinate proximity
    lines: list[list[WordTuple]] = []
    current_line: list[WordTuple] = []
    current_y: float | None = None

    for w in words_sorted:
        word_y = w[1]
        if current_y is None or abs(word_y - current_y) > Y_TOLERANCE:
            if current_line:
                lines.append(current_line)
            current_line = [w]
            current_y = word_y
        else:
            current_line.append(w)

    if current_line:
        lines.append(current_line)

    # Build text lines sorted left-to-right within each line
    text_lines = []
    for line_words in lines:
        sorted_words = sorted(line_words, key=lambda w: w[0])
        text = " ".join(w[4] for w in sorted_words)
        text_lines.append(text)

    return "\n".join(text_lines)


def clean_text(text: str) -> str:
    """Clean up PDF form artifacts for LLM readability."""
    # Replace checkbox markers: "q X" -> "[x]", "q" alone -> "[ ]"
    # Also handle Unicode ballot box variants: ❑ X -> [x], ❑ -> [ ]
    text = re.sub(r"\bq\s+X\b", "[x]", text)
    text = re.sub(r"❑\s*X\b", "[x]", text)
    text = re.sub(r"\bq\b", "[ ]", text)
    text = re.sub(r"❑", "[ ]", text)

    # Fix garbled section symbol (Cyrillic з → §)
    text = re.sub(r"\bз\s+(\d)", r"§ \1", text)

    # Remove blank field underscores (__________)
    text = re.sub(r"_{5,}", "", text)

    # Fix "$ ." and "$." artifacts (stray period from removed blank fields)
    text = re.sub(r"\$\.\s*(\d)", r"$\1", text)  # "$. 1000.00" -> "$1000.00"
    text = re.sub(r"\$\s+\.\s+(\d)", r"$\1", text)  # "$ . 250.00" -> "$250.00"
    text = re.sub(r"\$\s+\.", "$", text)  # trailing "$ ." with no number

    # Fix percent sign before number: "% 10.0" -> "10.0%"
    text = re.sub(r"%\s+(\d+\.?\d*)\b", r"\1%", text)

    # Clean up dollar signs followed by digits with extra space
    text = re.sub(r"\$\s+(\d)", r"$\1", text)

    # Fix duplicate unit numbers in addresses: "#2114 #2114" -> "#2114"
    text = re.sub(r"(#\d+)\s+\1", r"\1", text)

    # Collapse multiple spaces left by removals
    text = re.sub(r"  +", " ", text)

    # Remove trailing whitespace per line
    text = "\n".join(line.rstrip() for line in text.splitlines())

    return text


def clean_page_lines(text: str) -> str:
    """Remove page-level artifacts and fix line-splitting issues."""
    lines = text.splitlines()
    cleaned = []

    for line in lines:
        stripped = line.strip()

        # Remove PDF header timestamps (e.g., "2/20/2026 5:10 PM")
        if re.match(r"^\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}\s*(AM|PM)$", stripped):
            continue

        # Remove stray roman numeral page footers (i, ii, iii, iv, etc.)
        if re.match(r"^[ivxlc]+$", stripped) and len(stripped) <= 5:
            continue

        # Remove lone periods on their own line
        if stripped == ".":
            continue

        # Fix lines starting with ". " — merge into previous line
        if stripped.startswith(". ") and cleaned:
            cleaned[-1] = cleaned[-1] + stripped
            continue

        cleaned.append(line)

    return "\n".join(cleaned)


def extract_pdf_to_markdown(pdf_path: Path, output_path: Path) -> None:
    doc = pymupdf.open(str(pdf_path))

    output = []
    title = (doc.metadata or {}).get("title", pdf_path.stem) or pdf_path.stem
    output.append(f"# {title}")
    output.append("")
    output.append(f"**Pages:** {doc.page_count}")
    output.append("")
    output.append("---")
    output.append("")

    for i in range(doc.page_count):
        page = doc.load_page(i)
        raw_text = extract_page_text(page)
        if not raw_text.strip():
            continue

        cleaned = clean_page_lines(clean_text(raw_text))

        output.append(f"## Page {i + 1}")
        output.append("")
        output.append(cleaned.strip())
        output.append("")
        output.append("---")
        output.append("")

    doc.close()

    output_path.write_text("\n".join(output), encoding="utf-8")
    print(f"Wrote {output_path} ({output_path.stat().st_size:,} bytes)")


def _is_url(arg: str) -> bool:
    parsed = urlparse(arg)
    return parsed.scheme in ("http", "https")


def _download_pdf(url: str) -> Path:
    parsed = urlparse(url)
    filename = Path(parsed.path).name or "download.pdf"
    if not filename.lower().endswith(".pdf"):
        filename += ".pdf"
    tmp_dir = Path(tempfile.mkdtemp())
    dest = tmp_dir / filename
    print(f"Downloading {url} ...")
    urllib.request.urlretrieve(url, dest)
    print(f"Saved to {dest} ({dest.stat().st_size:,} bytes)")
    return dest


def main():
    if len(sys.argv) > 1:
        arg = sys.argv[1]
        if _is_url(arg):
            pdf_path = _download_pdf(arg)
        else:
            pdf_path = Path(arg).resolve()
    else:
        pdf_path = Path(__file__).parent / "Lease_Document.pdf"

    output_dir = Path(__file__).parent / "outputs"
    output_dir.mkdir(exist_ok=True)
    output_path = output_dir / (pdf_path.stem + ".md")

    if not pdf_path.exists():
        print(f"Error: {pdf_path} not found", file=sys.stderr)
        sys.exit(1)

    extract_pdf_to_markdown(pdf_path, output_path)


if __name__ == "__main__":
    main()
