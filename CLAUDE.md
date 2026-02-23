# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

A PDF-to-markdown converter ("lease-parser") that extracts text from PDF forms using word-level spatial reconstruction, then cleans up PDF artifacts to produce LLM-readable markdown. Built for lease documents and similar filled-in PDF forms where template text and user-entered values live in separate content streams.

## Commands

- **Run converter:** `uv run python main.py [path/to/file.pdf]` (defaults to `Lease_Document.pdf` if no arg given)
- **Install dependencies:** `uv sync`

## Architecture

The entire tool is a single-file script (`main.py`) with a linear pipeline:

1. **`extract_page_text(page)`** — Word-level spatial extraction. PDF forms store template labels and filled-in values in separate content streams; the default `get_text()` dumps them sequentially. This function extracts words with bounding boxes, groups them into lines by y-coordinate proximity (`Y_TOLERANCE = 5` points), and sorts left-to-right within each line.

2. **`clean_text(text)`** — Regex-based cleanup of PDF form artifacts: checkbox markers (`q X` → `[x]`), garbled section symbols (Cyrillic `з` → `§`), blank field underscores, stray dollar/percent formatting, duplicate unit numbers.

3. **`clean_page_lines(text)`** — Line-level cleanup: removes PDF header timestamps, roman numeral page footers, lone periods, and merges orphaned `. ` fragments into the previous line.

4. **`extract_pdf_to_markdown(pdf_path, output_path)`** — Orchestrates the pipeline: opens the PDF, runs each page through extract → clean_text → clean_page_lines, wraps in markdown with page headings, writes output.

## Conventions

- Python 3.14, managed with `uv`
- Single dependency: `pymupdf`
- Input PDFs go in `inputs/`, output markdown goes in `outputs/` (both gitignored)
