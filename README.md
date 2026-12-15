# latex-pdf-preflight

**`latex-pdf-preflight`** is an automated, zero-tolerance quality gate that catches the silent layout and typography bugs `pdflatex` lets slide with exit code `0`. Built as a plug-and-play **AI Agent Skill** (`SKILL.md`) and standalone CLI (`scripts/preflight.py`), it pairs static `.tex`/`.bib` linting with **PyMuPDF-powered geometric PDF auditing**—working seamlessly on both LaTeX projects (`tectonic`, `xelatex`, `pdflatex`) and standalone PDFs exported from Markdown, HTML, or Word. Any bare `hyperref` box, `\resizebox`-crushed table font, `Overfull \hbox > 10.0 pt`, `??` broken reference, 2D text overlap, margin overflow, orphan heading, leftover `TODO`/dev jargon, or venue page-limit violation (IEEE SPL, CommL/WCL, Elsevier) triggers a hard **Exit Code 1** block, outputting a `[PASS]/[WARN]/[FAIL]` scorecard, `preflight_report.md`, and 150 DPI page renders for final visual verification before you ship or submit.

## Features

- **Static `.tex` & `.bib` Linting**
  - Blocks bare `\usepackage{hyperref}` without `colorlinks` or `hidelinks`.
  - Blocks `\resizebox` on tables unless explicitly whitelisted (`% preflight: allow-resizebox`).
  - Blocks residual placeholders (`TODO`, `FIXME`, `TBD`, `XXX`) and internal dev jargon (`Route A/B`, `Stage 0`, `vX.Y`, `protocol deviation`).
  - Catches orphan float labels (`\label{fig:/tab:}` never referenced), missing `\includegraphics` targets, duplicate consecutive words, Chinese punctuation in English manuscripts, duplicate BibTeX keys, and straight double quotes.
  - Flags `Overfull \hbox > 10.0 pt` as hard failures; warns on missing `~` before `\ref`, bare math operators (`sin`/`max`), and incomplete BibTeX entries.
- **PyMuPDF Geometric & Rendering Audit (`.tex` or standalone `.pdf`)**
  - Detects blank pages, rendered `??` / `[?]`, margin overflows (`< 18 pt` from page edge), abnormal vertical gaps (`> 72 pt` after headings), 2D text-block/cross-column overlaps, bottom-of-column orphan headings, and crushed table fonts (`p25 < 6.5 pt`).
- **Venue Presets (`--venue`)**
  - `spl`: IEEE Signal Processing Letters (4+1 page & Page-5 references-only hard gate)
  - `comml`: IEEE Communications Letters / WCL (4-page 0-APC hard gate)
  - `elsevier`: Abstract word count check
- **Visual QA & Scorecard**
  - Prints a structured `[PASS]/[WARN]/[FAIL]` scorecard, writes `preflight_report.md`, and renders `Table`/`Figure` pages (or `--render-all`) at 150 DPI when `--render-dir` is specified.

## Requirements

- Python 3.10+
- [PyMuPDF](https://pymupdf.readthedocs.io/) (`fitz`) for PDF geometric auditing and page rendering:
  ```bash
  pip install pymupdf
  ```
- Optional LaTeX engine (`tectonic`, `xelatex`, or `pdflatex`) if compiling `.tex` sources.

## Usage

### Standalone CLI

```bash
# Lint, compile with pdflatex, check IEEE SPL venue rules, and render pages for visual QA
python scripts/preflight.py path/to/main.tex --engine pdflatex --venue spl --render-dir ./preflight_out --render-all

# Audit an already-compiled or standalone PDF (e.g., exported from Markdown/HTML/Word)
python scripts/preflight.py path/to/document.pdf --render-dir ./preflight_out

# Static lint only (no LaTeX compilation)
python scripts/preflight.py path/to/main.tex --engine none
```

### Use as an AI Agent Skill

Copy this folder into your agent's skills directory (for example `~/.gemini/config/skills/latex-pdf-preflight` or `<workspace>/.gemini/skills/latex-pdf-preflight`). The agent will automatically discover `SKILL.md` and run `scripts/preflight.py` before delivering `.tex` or `.pdf` outputs.

## License

MIT
