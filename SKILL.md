---
name: latex-pdf-preflight
description: Mandatory automated pre-flight lint, build, and visual QA gate for all LaTeX-to-PDF documents (papers, reports, theses). Use whenever compiling, editing, or delivering any .tex / PDF document to prevent hyperref border boxes, \resizebox table font distortion, undefined references, severe Overfull \hbox overflows, and unverified visual defects.
---

# LaTeX / PDF Preflight Gate

Whenever you edit or compile any `.tex` file to PDF, or deliver **any** standalone `.pdf` (including HTML/Markdown/Word exports) in **any** project, you MUST run the bundled preflight script (`preflight.py` auto-detects `.pdf` inputs and runs direct geometric + raw-markup-leak audits).

## Command

```bash
python "<skill-dir>/scripts/preflight.py" "<path/to/main.tex>" --engine pdflatex --venue spl --render-dir "<scratch-or-temp-dir>" --render-all
```

Supported `--engine` values: `tectonic` (default), `xelatex`, `pdflatex`, `none` (lint-only).
Supported `--venue` presets: `none` (default), `spl` (4+1 page & Page-5-refs-only hard gate), `comml` (4-page 0-APC hard gate), `elsevier` (abstract word count check).

## Hard-Fail Rules (Exit Code 1 — Blocks Delivery)

1. **No bare `hyperref`**: `\usepackage{hyperref}` without `colorlinks` or `hidelinks` is forbidden.
2. **No `\resizebox` on tables**: Blocked unless `% preflight: allow-resizebox` is explicitly placed on the preceding line.
3. **No residual placeholders or internal dev jargon**: `TODO`, `FIXME`, `TBD`, `XXX`, `Route A/B`, `Stage 0`, `v\d+\.\d+`, `protocol deviation` are hard-blocked (`% preflight: allow-jargon` to whitelist).
4. **No orphan floats or missing graphics**: Every `\label{fig:/tab:}` must be referenced; every `\includegraphics` target must exist.
5. **Typography & BibTeX integrity**: No duplicate consecutive words (`the the`), no Chinese punctuation in English manuscripts, no duplicate BibTeX keys; warns on missing `~` before `\ref`.
6. **PDF geometric & rendering audit (PyMuPDF)**: Hard-blocks blank pages, rendered `??`/`[?]`, safety-margin overflows (`< 18 pt` from page edge), abnormal vertical gaps (`> 72 pt` after headings), 2D text-block/cross-column overlaps, bottom-of-column orphan headings, and crushed table fonts (`p25 < 6.5 pt`).
7. **No severe overflows & quotes**: Any `Overfull \hbox > 10.0 pt` (tables, equations, or prose) and straight double quotes (`"word"`) hard-fail; bare math operators (`sin`/`max`) and incomplete BibTeX entries warn.
8. **Venue hard gates (`--venue`)**: Enforces IEEE SPL 4+1 page / Page-5-refs-only limit and IEEE CommL/WCL 4-page 0-APC limit.

## Scorecard & Mandatory Visual QA

`preflight.py` prints a structured `[PASS]/[WARN]/[FAIL]` scorecard and writes `<render-dir>/preflight_report.md`. When `--render-dir` is provided, it also renders all `Table`/`Figure` pages at 150 DPI for quick visual verification before final delivery.
