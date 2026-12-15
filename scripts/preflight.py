#!/usr/bin/env python3
"""
LaTeX / PDF Automated Preflight Gate (v2.0)
Full-stack static + build + PDF geometric audit + structured scorecard.
"""

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path


def strip_comment(raw: str) -> str:
    return re.sub(r"(?<!\\)%.*$", "", raw)


def lint_tex(tex_path: Path) -> dict:
    """Run all static .tex and .bib checks. Returns dict of check_name -> (status, messages)."""
    results: dict[str, tuple[str, list[str]]] = {}
    lines = tex_path.read_text(encoding="utf-8", errors="replace").splitlines()
    full_uncommented = "\n".join(strip_comment(r) for r in lines)

    # 1. Hyperref options
    href_errs: list[str] = []
    for idx, raw in enumerate(lines, start=1):
        line = strip_comment(raw)
        m = re.search(r"\\usepackage(\[[^\]]*\])?\{hyperref\}", line)
        if m:
            opts = m.group(1) or ""
            if "colorlinks" not in opts and "hidelinks" not in opts:
                href_errs.append(f"[L{idx}] Bare \\usepackage{{hyperref}} without colorlinks/hidelinks.")
    results["hyperref_styling"] = ("FAIL" if href_errs else "PASS", href_errs)

    # 2. Table \resizebox
    rb_errs: list[str] = []
    rb_warns: list[str] = []
    in_table = False
    for idx, raw in enumerate(lines, start=1):
        line = strip_comment(raw)
        if re.search(r"\\begin\{table\*?\}", line):
            in_table = True
        if re.search(r"\\end\{table\*?\}", line):
            in_table = False
        if in_table and r"\resizebox" in line:
            prev_raw = lines[idx - 2].strip() if idx >= 2 else ""
            if "preflight: allow-resizebox" not in prev_raw:
                rb_errs.append(f"[L{idx}] \\resizebox in table without '% preflight: allow-resizebox'.")
            else:
                rb_warns.append(f"[L{idx}] Whitelisted \\resizebox in table.")
    if rb_errs:
        results["table_resizebox"] = ("FAIL", rb_errs + rb_warns)
    elif rb_warns:
        results["table_resizebox"] = ("WARN", rb_warns)
    else:
        results["table_resizebox"] = ("PASS", [])

    # 3. Placeholders & internal dev jargon
    jargon_errs: list[str] = []
    for idx, raw in enumerate(lines, start=1):
        if "preflight: allow-jargon" in raw:
            continue
        line = strip_comment(raw)
        m_ph = re.search(r"\b(TODO|FIXME|TBD|XXX)\b", line)
        if m_ph:
            jargon_errs.append(f"[L{idx}] Residual placeholder '{m_ph.group(1)}'.")
        m_jg = re.search(r"\b(Route\s+[A-Z]|Stage\s+0|v\d+\.\d+|protocol\s+deviation)\b", line, re.IGNORECASE)
        if m_jg:
            jargon_errs.append(f"[L{idx}] Internal dev jargon '{m_jg.group(1)}'.")
    results["placeholders_and_jargon"] = ("FAIL" if jargon_errs else "PASS", jargon_errs)

    # 4. Orphan floats & missing graphics
    float_errs: list[str] = []
    labels = re.findall(r"\\label\{((?:fig|tab):[^}]+)\}", full_uncommented)
    refs = set(re.findall(r"\\(?:eq|auto|c|C)?ref\{([^}]+)\}", full_uncommented))
    for lb in labels:
        if lb not in refs:
            float_errs.append(f"Orphan float label '\\label{{{lb}}}' is never referenced.")

    gpaths = [tex_path.parent]
    for m_gp in re.finditer(r"\\graphicspath\{((?:\{[^}]+\})+)\}", full_uncommented):
        for sub in re.findall(r"\{([^}]+)\}", m_gp.group(1)):
            gpaths.append((tex_path.parent / sub).resolve())

    for m_img in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", full_uncommented):
        rel = m_img.group(1).strip()
        found = False
        for gp in gpaths:
            p = gp / rel
            candidates = [p] if p.suffix else [p.with_suffix(ext) for ext in (".pdf", ".png", ".jpg", ".jpeg", ".eps")]
            if any(c.exists() for c in candidates):
                found = True
                break
        if not found:
            float_errs.append(f"Missing graphic file referenced by \\includegraphics{{{rel}}}.")
    results["floats_and_graphics"] = ("FAIL" if float_errs else "PASS", float_errs)

    # 5. Typography: duplicate words, Chinese punctuation in English paper, missing ~ before \ref
    typo_errs: list[str] = []
    typo_warns: list[str] = []
    ascii_chars = sum(1 for c in full_uncommented if c.isascii() and c.isalpha())
    cjk_chars = sum(1 for c in full_uncommented if "\u4e00" <= c <= "\u9fff")
    is_english_paper = ascii_chars > 5 * max(cjk_chars, 1)

    for idx, raw in enumerate(lines, start=1):
        line = strip_comment(raw)
        # Duplicate consecutive words (ignore LaTeX commands)
        m_dup = re.search(r"\b([A-Za-z]{2,})\s+\1\b", line, re.IGNORECASE)
        if m_dup and m_dup.group(1).lower() not in ("had", "that"):
            typo_errs.append(f"[L{idx}] Duplicate word '{m_dup.group(0)}'.")
        # Chinese punctuation in English paper
        if is_english_paper:
            m_cn = re.search(r"[，。；：（）【】“”‘’、！？]", line)
            if m_cn:
                typo_errs.append(f"[L{idx}] Chinese punctuation '{m_cn.group(0)}' in English manuscript.")
        # Missing non-breaking space ~ before \ref
        m_nbsp = re.search(r"\b(Table|Fig\.|Figure|Section|Eq\.)\s+\\ref\{", line)
        if m_nbsp:
            typo_warns.append(f"[L{idx}] Use '~' instead of space in '{m_nbsp.group(1)} \\ref'.")

    if typo_errs:
        results["typography_and_punctuation"] = ("FAIL", typo_errs + typo_warns)
    elif typo_warns:
        results["typography_and_punctuation"] = ("WARN", typo_warns)
    else:
        results["typography_and_punctuation"] = ("PASS", [])

    # 6. BibTeX duplicate keys
    bib_errs: list[str] = []
    for m_bib in re.finditer(r"\\bibliography\{([^}]+)\}", full_uncommented):
        for bname in m_bib.group(1).split(","):
            bname = bname.strip()
            bpath = tex_path.parent / (bname if bname.endswith(".bib") else f"{bname}.bib")
            if bpath.exists():
                seen_keys: set[str] = set()
                for bline in bpath.read_text(encoding="utf-8", errors="replace").splitlines():
                    mk = re.match(r"^\s*@\w+\{([^,\s]+)\s*,", bline)
                    if mk:
                        k = mk.group(1)
                        if k in seen_keys:
                            bib_errs.append(f"Duplicate BibTeX key '{k}' in {bpath.name}.")
                        seen_keys.add(k)
    results["bibtex_integrity"] = ("FAIL" if bib_errs else "PASS", bib_errs)

    # 7. Straight double quotes in prose (FAIL) & bare math operators (WARN)
    quote_errs: list[str] = []
    math_warns: list[str] = []
    in_body = False
    for idx, raw in enumerate(lines, start=1):
        clean = strip_comment(raw)
        if r"\begin{document}" in clean:
            in_body = True
            continue
        if not in_body:
            continue
        # Remove \texttt{...}, \url{...}, \href{...}{...} before checking straight quotes
        prose_only = re.sub(r"\\(?:texttt|url|href|label|ref|cite)\{[^}]*\}", "", clean)
        if re.search(r'(?<!\\)"[^"\n]{1,60}"', prose_only):
            quote_errs.append(f"[L{idx}] Straight double quotes found; use ``...'' in LaTeX.")
        for m_math in re.finditer(r"\$([^$]+)\$", clean):
            expr = m_math.group(1)
            for m_op in re.finditer(r"(?<![\\a-zA-Z])(sin|cos|tan|log|exp|max|min)(?![a-zA-Z])", expr):
                math_warns.append(f"[L{idx}] Bare math operator '{m_op.group(1)}' in inline math; consider '\\{m_op.group(1)}'.")
    results["straight_quotes"] = ("FAIL" if quote_errs else "PASS", quote_errs)
    results["math_operators"] = ("WARN" if math_warns else "PASS", math_warns[:10])

    # 8. BibTeX completeness (WARN on missing year/title/doi)
    bib_warns: list[str] = []
    for m_bib in re.finditer(r"\\bibliography\{([^}]+)\}", full_uncommented):
        for bname in m_bib.group(1).split(","):
            bname = bname.strip()
            bpath = tex_path.parent / (bname if bname.endswith(".bib") else f"{bname}.bib")
            if bpath.exists():
                btext = bpath.read_text(encoding="utf-8", errors="replace")
                for m_ent in re.finditer(r"@(\w+)\{([^,\s]+)\s*,([\s\S]*?)\n\}", btext):
                    etype, ekey, ebody = m_ent.group(1).lower(), m_ent.group(2), m_ent.group(3)
                    if etype in ("string", "preamble", "comment"):
                        continue
                    missing = []
                    if not re.search(r"\byear\s*=", ebody, re.I):
                        missing.append("year")
                    if not re.search(r"\btitle\s*=", ebody, re.I):
                        missing.append("title")
                    if not re.search(r"\bdoi\s*=", ebody, re.I):
                        missing.append("doi")
                    if missing:
                        bib_warns.append(f"BibTeX '{ekey}' missing: {', '.join(missing)}.")
    results["bibtex_completeness"] = ("WARN" if bib_warns else "PASS", bib_warns[:10])

    return results


def compile_tex(tex_path: Path, engine: str) -> tuple[int, str]:
    cwd = tex_path.parent
    fname = tex_path.name
    exe = shutil.which(engine) or engine
    if engine == "tectonic":
        cmd = [exe, fname]
    elif engine in ("xelatex", "pdflatex"):
        cmd = [exe, "-interaction=nonstopmode", "-halt-on-error", fname]
    else:
        return 0, ""

    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, (proc.stdout or "") + "\n" + (proc.stderr or "")


def parse_build_log(log_text: str, tex_path: Path, max_overfull_pt: float) -> dict:
    results: dict[str, tuple[str, list[str]]] = {}
    table_lines: set[int] = set()
    lines = tex_path.read_text(encoding="utf-8", errors="replace").splitlines()
    in_table = False
    for idx, raw in enumerate(lines, start=1):
        if re.search(r"\\begin\{table\*?\}", raw):
            in_table = True
        if in_table:
            table_lines.add(idx)
        if re.search(r"\\end\{table\*?\}", raw):
            in_table = False

    ref_errs: list[str] = []
    if re.search(r"Citation `.*?' on page .*? undefined|Reference `.*?' on page .*? undefined|There were undefined references", log_text):
        ref_errs.append("Build log reports undefined references or citations.")
    results["build_undefined_refs"] = ("FAIL" if ref_errs else "PASS", ref_errs)

    ov_errs: list[str] = []
    ov_warns: list[str] = []
    seen: set[tuple[int, float]] = set()
    for m in re.finditer(r"(?::(\d+): )?Overfull \\hbox \(([0-9.]+)pt too wide\)(?: in paragraph at lines (\d+)--(\d+)|.*?at line (\d+))?", log_text):
        lno = int(m.group(1) or m.group(3) or m.group(5) or 0)
        pts = float(m.group(2))
        if (lno, pts) in seen:
            continue
        seen.add((lno, pts))
        if pts > max_overfull_pt:
            tag = "table" if lno in table_lines else "equation/prose"
            ov_errs.append(f"[L{lno}] Severe {tag} Overfull \\hbox ({pts:.1f}pt > {max_overfull_pt:.1f}pt).")
        elif pts > 4.0:
            ov_warns.append(f"[L{lno}] Minor Overfull \\hbox ({pts:.1f}pt).")
    if ov_errs:
        results["overfull_hbox"] = ("FAIL", ov_errs + ov_warns)
    elif ov_warns:
        results["overfull_hbox"] = ("WARN", ov_warns)
    else:
        results["overfull_hbox"] = ("PASS", [])

    return results


def inspect_pdf_geometry(
    pdf_path: Path,
    tex_path: Path | None = None,
    min_table_pt: float = 6.5,
    min_fig_pt: float = 6.0,
    min_dpi: float = 300.0,
    margin_pt: float = 18.0,
) -> dict:
    results: dict[str, tuple[str, list[str]]] = {}
    try:
        import pymupdf
    except ImportError:
        results["pdf_geometry"] = ("WARN", ["pymupdf not installed; skipping PDF scan."])
        return results

    doc = pymupdf.open(str(pdf_path))
    blank_errs: list[str] = []
    qmark_errs: list[str] = []
    markup_errs: list[str] = []
    margin_errs: list[str] = []
    vgap_errs: list[str] = []
    overlap_errs: list[str] = []
    orphan_errs: list[str] = []
    font_errs: list[str] = []
    font_info: list[str] = []
    dpi_errs: list[str] = []
    dpi_warns: list[str] = []

    for i, page in enumerate(doc, start=1):
        rect = page.rect
        text = page.get_text().strip()
        if not text and len(page.get_images()) == 0 and len(page.get_drawings()) == 0:
            blank_errs.append(f"[Page {i}] Blank page detected.")
        if re.search(r"(\?\?|\[\?\])", text):
            qmark_errs.append(f"[Page {i}] Rendered '??' or '[?]' found in PDF text.")
        if re.search(r"(\$\$[^$]{2,}\$\$|\\frac\{|\\begin\{equation\}|^#{2,4}\s+\S|\*\*[^*\n]{2,40}\*\*|<div[\s>]|&nbsp;)", text, re.M):
            markup_errs.append(f"[Page {i}] Unrendered LaTeX/Markdown/HTML markup leaked into PDF text.")

        # Raster image effective DPI check
        for img_info in page.get_image_info(xrefs=True):
            pw, ph = img_info.get("width", 0), img_info.get("height", 0)
            ibbox = img_info.get("bbox")
            if pw > 0 and ph > 0 and ibbox:
                w_in = (ibbox[2] - ibbox[0]) / 72.0
                h_in = (ibbox[3] - ibbox[1]) / 72.0
                if w_in > 0.2 and h_in > 0.2:
                    eff_dpi = min(pw / w_in, ph / h_in)
                    if eff_dpi < min_dpi * 0.67:
                        dpi_errs.append(f"[Page {i}] Low-res raster image ({eff_dpi:.0f} DPI < {min_dpi:.0f} DPI).")
                    elif eff_dpi < min_dpi:
                        dpi_warns.append(f"[Page {i}] Raster image slightly below target ({eff_dpi:.0f} DPI < {min_dpi:.0f} DPI).")

        # Margin overflow check on text blocks & images
        pdict = page.get_text("dict")
        has_table_caption = False
        table_cap_y = 0.0
        span_sizes_below_cap: list[float] = []

        for b in pdict.get("blocks", []):
            bx0, by0, bx1, by1 = b["bbox"]
            if b["type"] in (0, 1):  # text or image
                if bx0 < margin_pt or bx1 > rect.width - margin_pt or by0 < margin_pt or by1 > rect.height - margin_pt:
                    margin_errs.append(
                        f"[Page {i}] Element bbox ({bx0:.1f},{by0:.1f},{bx1:.1f},{by1:.1f}) "
                        f"violates {margin_pt:.0f}pt safety margin on {rect.width:.0f}x{rect.height:.0f}pt page."
                    )
            if b["type"] == 0:
                for line in b.get("lines", []):
                    ltxt = "".join(s["text"] for s in line.get("spans", [])).strip()
                    if re.match(r"^Table\s+\d+:", ltxt):
                        has_table_caption = True
                        table_cap_y = line["bbox"][3]
                    elif has_table_caption and line["bbox"][1] > table_cap_y and line["bbox"][1] < table_cap_y + 260:
                        for s in line.get("spans", []):
                            stxt = s["text"].strip()
                            if len(stxt) >= 3 and s["size"] > 4.0:
                                span_sizes_below_cap.append(s["size"])

        # Vector drawings / table rules margin overflow check
        worst_vec_err = None
        for drw in page.get_drawings():
            dr = drw.get("rect")
            if dr is None:
                continue
            dw = dr.x1 - dr.x0
            if dw < 20.0:
                continue
            if dr.x0 < margin_pt or dr.x1 > rect.width - margin_pt:
                worst_vec_err = (
                    f"[Page {i}] Vector/table rule bbox ({dr.x0:.1f},{dr.y0:.1f},{dr.x1:.1f},{dr.y1:.1f}) "
                    f"violates {margin_pt:.0f}pt safety margin on {rect.width:.0f}x{rect.height:.0f}pt page."
                )
        if worst_vec_err:
            margin_errs.append(worst_vec_err)

        if has_table_caption and span_sizes_below_cap:
            span_sizes_below_cap.sort()
            p25 = span_sizes_below_cap[len(span_sizes_below_cap) // 4]
            font_info.append(f"[Page {i}] Table body p25 font size = {p25:.1f}pt")
            if p25 < min_table_pt:
                font_errs.append(
                    f"[Page {i}] Table font crushed too small (p25={p25:.1f}pt < {min_table_pt:.1f}pt)."
                )

        # Abnormal vertical gap check after section/References heading in same column
        mid_x = rect.width / 2.0
        col_blocks: dict[int, list[tuple[float, float, str]]] = {0: [], 1: []}
        for b in pdict.get("blocks", []):
            if b["type"] == 0:
                bx0, by0, bx1, by1 = b["bbox"]
                btxt = " ".join("".join(s["text"] for s in ln.get("spans", [])) for ln in b.get("lines", [])).strip()
                if not btxt or by0 < 40:
                    continue
                col = 0 if (bx0 + bx1) / 2.0 < mid_x else 1
                col_blocks[col].append((by0, by1, btxt))
        for col, blist in col_blocks.items():
            blist.sort(key=lambda t: t[0])
            for idx_b in range(len(blist) - 1):
                _, y1_cur, txt_cur = blist[idx_b]
                y0_nxt, _, _ = blist[idx_b + 1]
                gap = y0_nxt - y1_cur
                if gap > 72.0 and (re.match(r"^(References|REFERENCES|[IVX]+\.\s)", txt_cur)):
                    vgap_errs.append(
                        f"[Page {i} col {col+1}] Abnormal vertical gap ({gap:.1f}pt > 72pt) after heading '{txt_cur[:30]}'."
                    )
            if blist:
                y0_last, y1_last, txt_last = blist[-1]
                if (
                    y1_last > rect.height * 0.55
                    and re.match(r"^(?:S-[IVX]+\.|[IVX]+\.|[A-Z]\.|\d+(?:\.\d+)*\.?)\s+[A-Z]", txt_last)
                    and len(txt_last) < 85
                ):
                    orphan_errs.append(
                        f"[Page {i} col {col+1}] Orphan heading at bottom of column: '{txt_last[:45]}'."
                    )

        # Cross-column gutter intrusion check (left-column block colliding with right-column block at same y)
        tblocks_all = [b for b in pdict.get("blocks", []) if b["type"] == 0 and (b["bbox"][2] - b["bbox"][0]) > 15.0 and b["bbox"][1] >= 40.0]
        right_blocks = [b for b in tblocks_all if b["bbox"][0] > mid_x - 2.0]
        for b in tblocks_all:
            bx0, by0, bx1, by1 = b["bbox"]
            bw = bx1 - bx0
            # Skip centered full-width titles/authors/tables
            if bw > rect.width * 0.62 or abs((bx0 + bx1) / 2.0 - mid_x) < 35.0:
                continue
            if bx0 < mid_x - 40.0 and bx1 > mid_x + 4.0:
                # Confirm a right-column block overlaps vertically with this intruding block
                for rb in right_blocks:
                    rx0, ry0, rx1, ry1 = rb["bbox"]
                    if min(by1, ry1) - max(by0, ry0) > 3.0 and bx1 > rx0 - 2.0:
                        btxt = " ".join("".join(s["text"] for s in ln.get("spans", [])) for ln in b.get("lines", [])).strip()
                        overlap_errs.append(
                            f"[Page {i}] Left-column text/eq collides with right column (x1={bx1:.1f} >= rx0={rx0:.1f}): '{btxt[:35]}'."
                        )
                        break

    # Embedded vector PDF figure minimum font size check (only when .tex is provided)
    fig_font_errs: list[str] = []
    fig_font_info: list[str] = []
    if tex_path is not None and tex_path.exists():
        full_tex = "\n".join(strip_comment(r) for r in tex_path.read_text(encoding="utf-8", errors="replace").splitlines())
        for m_img in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", full_tex):
            rel = m_img.group(1).strip()
            p = tex_path.parent / rel
            if not p.suffix:
                p = p.with_suffix(".pdf")
            if p.exists() and p.suffix.lower() == ".pdf":
                fdoc = pymupdf.open(str(p))
                fsizes: list[float] = []
                for fpage in fdoc:
                    for b in fpage.get_text("dict").get("blocks", []):
                        if b["type"] == 0:
                            for ln in b.get("lines", []):
                                for sp in ln.get("spans", []):
                                    if len(sp["text"].strip()) >= 2 and sp["size"] > 3.5:
                                        fsizes.append(sp["size"])
                if fsizes:
                    min_s = min(fsizes)
                    fig_font_info.append(f"{p.name}: min font = {min_s:.1f}pt")
                    if min_s < min_fig_pt:
                        fig_font_errs.append(f"{p.name}: figure text too small ({min_s:.1f}pt < {min_fig_pt:.1f}pt).")

    results["pdf_blank_pages"] = ("FAIL" if blank_errs else "PASS", blank_errs)
    results["pdf_undefined_qmarks"] = ("FAIL" if qmark_errs else "PASS", qmark_errs)
    results["pdf_raw_markup_leak"] = ("FAIL" if markup_errs else "PASS", markup_errs)
    results["pdf_margin_overflow"] = ("FAIL" if margin_errs else "PASS", margin_errs)
    results["pdf_vertical_gaps"] = ("FAIL" if vgap_errs else "PASS", vgap_errs)
    results["pdf_column_overlap"] = ("FAIL" if overlap_errs else "PASS", overlap_errs)
    results["pdf_orphan_headings"] = ("FAIL" if orphan_errs else "PASS", orphan_errs)
    results["pdf_table_font_size"] = ("FAIL" if font_errs else "PASS", font_errs if font_errs else font_info)
    results["pdf_figure_font_size"] = ("FAIL" if fig_font_errs else "PASS", fig_font_errs if fig_font_errs else fig_font_info)
    if dpi_errs:
        results["raster_image_dpi"] = ("FAIL", dpi_errs + dpi_warns)
    elif dpi_warns:
        results["raster_image_dpi"] = ("WARN", dpi_warns)
    else:
        results["raster_image_dpi"] = ("PASS", [])
    return results


def check_venue_rules(pdf_path: Path, tex_path: Path, venue: str) -> dict:
    if not venue or venue == "none":
        return {}
    results: dict[str, tuple[str, list[str]]] = {}
    errs: list[str] = []
    warns: list[str] = []
    try:
        import pymupdf
        doc = pymupdf.open(str(pdf_path))
        npages = len(doc)
    except Exception:
        return {"venue_rules": ("WARN", ["Could not open PDF for venue checks."])}

    raw_tex = tex_path.read_text(encoding="utf-8", errors="replace")
    m_abs = re.search(r"\\begin\{abstract\}([\s\S]*?)\\end\{abstract\}", raw_tex)
    abs_words = len(re.findall(r"\b\w+\b", re.sub(r"\\[a-zA-Z]+\{[^}]*\}", " ", m_abs.group(1)))) if m_abs else 0

    if venue == "spl":
        if npages > 5:
            errs.append(f"IEEE SPL hard limit exceeded: {npages} pages > 5 pages (4 body + 1 refs).")
        elif npages == 5:
            p5_text = doc[4].get_text().strip()
            if not re.search(r"\bReferences\b", p5_text, re.I):
                errs.append("IEEE SPL Page 5 must contain ONLY References (no 'References' heading found).")
            elif re.search(r"\b(Fig\.|Table\s+[IVX0-9]+|Section\s+[IVX0-9]+)\b", p5_text.split("References")[0]):
                errs.append("IEEE SPL Page 5 contains body/float content before References.")
        if abs_words > 200:
            warns.append(f"IEEE SPL abstract length is ~{abs_words} words (recommended <= 200).")
    elif venue == "comml":
        if npages > 4:
            errs.append(f"IEEE CommL/WCL 0-APC limit exceeded: {npages} pages > 4 pages (Page 5 incurs $220 fee).")
        if abs_words > 150:
            warns.append(f"IEEE CommL/WCL abstract length is ~{abs_words} words (recommended <= 150).")
    elif venue == "elsevier":
        if abs_words > 250:
            warns.append(f"Elsevier abstract length is ~{abs_words} words (recommended <= 250).")

    if errs:
        results["venue_rules"] = ("FAIL", errs + warns)
    elif warns:
        results["venue_rules"] = ("WARN", warns)
    else:
        results["venue_rules"] = ("PASS", [f"venue={venue}, pages={npages}, abstract~{abs_words} words"])
    return results


def render_float_pages(pdf_path: Path, render_dir: Path, dpi: int = 150, render_all: bool = False, alert_pages: set[int] | None = None) -> list[Path]:
    try:
        import pymupdf
    except ImportError:
        return []
    render_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(pdf_path))
    rendered: list[Path] = []
    npages = len(doc)
    alert_pages = alert_pages or set()
    for i, page in enumerate(doc):
        pno = i + 1
        text = page.get_text()
        is_float = any(re.match(r"^(Table|TABLE|Fig\.|Figure)\s+[IVX0-9]+", ln.strip()) for ln in text.splitlines())
        if render_all or is_float or pno in (1, npages) or pno in alert_pages:
            out_png = render_dir / f"preflight_p{pno:02d}.png"
            page.get_pixmap(dpi=dpi).save(str(out_png))
            rendered.append(out_png)
    return rendered


def write_report(report_path: Path, tex_path: Path, all_results: dict, pngs: list[Path]) -> None:
    lines = [
        f"# Preflight Report: `{tex_path.name}`",
        "",
        "| Check | Status | Details |",
        "| :--- | :---: | :--- |",
    ]
    for name, (status, msgs) in all_results.items():
        badge = {"PASS": "PASS", "WARN": "WARN", "FAIL": "**FAIL**"}[status]
        detail = "; ".join(msgs[:3]) + (f" (+{len(msgs)-3} more)" if len(msgs) > 3 else "") if msgs else "OK"
        lines.append(f"| `{name}` | {badge} | {detail} |")
    if pngs:
        lines.append("")
        lines.append("## Rendered Figure/Table Pages")
        for p in pngs:
            lines.append(f"- `{p}`")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="LaTeX/PDF Automated Preflight Gate v2.0")
    parser.add_argument("tex_file", help="Path to main .tex file")
    parser.add_argument("--engine", choices=["tectonic", "xelatex", "pdflatex", "none"], default="tectonic")
    parser.add_argument("--max-overfull", type=float, default=10.0)
    parser.add_argument("--min-table-pt", type=float, default=6.5)
    parser.add_argument("--venue", choices=["none", "spl", "comml", "elsevier"], default="none")
    parser.add_argument("--render-dir", type=str, default="")
    parser.add_argument("--render-all", action="store_true")
    args = parser.parse_args()

    tex_path = Path(args.tex_file).resolve()
    if not tex_path.exists():
        print(f"[FAIL] File not found: {tex_path}", file=sys.stderr)
        return 1

    all_results: dict[str, tuple[str, list[str]]] = {}
    pngs: list[Path] = []

    if tex_path.suffix.lower() == ".pdf":
        all_results.update(inspect_pdf_geometry(tex_path, tex_path=None, min_table_pt=args.min_table_pt))
        if args.render_dir:
            alert_pages = set()
            for st, msgs in all_results.values():
                if st in ("WARN", "FAIL"):
                    for m in msgs:
                        for mp in re.finditer(r"\[Page (\d+)", m):
                            alert_pages.add(int(mp.group(1)))
            pngs = render_float_pages(tex_path, Path(args.render_dir), render_all=args.render_all, alert_pages=alert_pages)
    else:
        all_results.update(lint_tex(tex_path))
        lint_failed = any(st == "FAIL" for st, _ in all_results.values())
        if not lint_failed and args.engine != "none":
            rc, log_text = compile_tex(tex_path, args.engine)
            if rc != 0:
                all_results["tex_compile"] = ("FAIL", [f"{args.engine} exited with code {rc}"])
            else:
                all_results["tex_compile"] = ("PASS", [])
                all_results.update(parse_build_log(log_text, tex_path, args.max_overfull))
                pdf_path = tex_path.with_suffix(".pdf")
                if pdf_path.exists():
                    all_results.update(inspect_pdf_geometry(pdf_path, tex_path, min_table_pt=args.min_table_pt))
                    all_results.update(check_venue_rules(pdf_path, tex_path, args.venue))
                    if args.render_dir:
                        alert_pages = set()
                        for st, msgs in all_results.values():
                            if st in ("WARN", "FAIL"):
                                for m in msgs:
                                    for mp in re.finditer(r"\[Page (\d+)", m):
                                        alert_pages.add(int(mp.group(1)))
                        pngs = render_float_pages(pdf_path, Path(args.render_dir), render_all=args.render_all, alert_pages=alert_pages)

    # Print structured scorecard
    print(f"\n================ PREFLIGHT SCORECARD: {tex_path.name} ================")
    for name, (status, msgs) in all_results.items():
        print(f"  [{status:4s}] {name}")
        for m in msgs[:5]:
            print(f"         - {m}")
        if len(msgs) > 5:
            print(f"         - ... (+{len(msgs)-5} more)")

    if args.render_dir:
        rep = Path(args.render_dir) / "preflight_report.md"
        write_report(rep, tex_path, all_results, pngs)
        print(f"\n  Report: {rep}")
        print(f"  Rendered PNGs: {len(pngs)} float page(s)")

    failed_checks = [k for k, (st, _) in all_results.items() if st == "FAIL"]
    if failed_checks:
        print(f"\n=== PREFLIGHT BLOCKED ({len(failed_checks)} failed check(s): {', '.join(failed_checks)}) ===")
        return 1
    print("\n=== PREFLIGHT PASSED (ALL GATES GREEN) ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
