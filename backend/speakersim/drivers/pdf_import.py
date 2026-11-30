"""Read Thiele-Small parameters from a manufacturer's datasheet (PDF or pasted text).

Heuristic: the PDF text is extracted (pypdf, BSD), each line is searched for the
usual labels (Fs, Re, Qms, Vas, Sd, BL ... in the styles different manufacturers
use), the first number after the label is taken and its unit converted to the
library's datasheet units. The result is a *draft* record for the user to review;
it never goes into the library without confirmation.
"""
from __future__ import annotations

import re
from pathlib import Path

NUM = r"([-+]?\d+(?:[.,]\d+)?)"

# key -> (label regex, {unit regex: factor to the library unit}, default unit factor)
FIELDS = {
    "Fs_Hz": (r"\bF\s*s\b|\bF\s*0\b|\bf\s*res\b|resonan(?:ce|t) frequency", {}, 1.0),
    "Re_ohm": (r"\bR\s*e\b|\bR\s*evc\b|\bDC resistance|voice ?coil (?:dc )?resistance", {}, 1.0),
    "Le_mH": (r"\bL\s*e\b|\bL\s*evc\b|voice ?coil inductance", {r"[uµμ]h": 1e-3, r"mh": 1.0}, 1.0),
    "Qms": (r"\bQ\s*ms\b|mechanical q", {}, 1.0),
    "Qes": (r"\bQ\s*es\b|electrical q", {}, 1.0),
    "Qts": (r"\bQ\s*ts\b|total q", {}, 1.0),
    "Vas_L": (r"\bV\s*as\b|equivalent (?:air )?(?:compliance )?volume",
              {r"ft\s*3|ft\^?3|cu\.?\s*ft|cubic f": 28.3168, r"m\s*3|m\^3": 1000.0, r"cm\s*3|cm\^3": 1e-3,
               r"l\b|lit|dm": 1.0}, 1.0),
    "Sd_cm2": (r"\bS\s*d\b|effective (?:piston|radiating|cone|diaphragm) area|piston area",
               {r"cm\s*2|cm\^2|cm²|sq\.?\s*cm": 1.0, r"mm\s*2|mm\^2|mm²": 0.01, r"m\s*2|m\^2|m²": 1e4,
                r"in\s*2|in\^2|sq\.?\s*in": 6.4516}, 1.0),
    "Mms_g": (r"\bM\s*ms\b|moving mass", {r"kg": 1000.0, r"g\b|gr": 1.0}, 1.0),
    "Mmd_g": (r"\bM\s*md\b", {r"kg": 1000.0, r"g\b": 1.0}, 1.0),
    "Cms_mm_per_N": (r"\bC\s*ms\b|suspension compliance|mechanical compliance",
                     {r"[uµμ]m\s*/\s*n": 1e-3, r"mm\s*/\s*n": 1.0, r"m\s*/\s*n": 1e3}, 1.0),
    "Bl_Tm": (r"\bB\s*[x·*\-]?\s*L\b|force factor|motor strength|\bBL\b", {}, 1.0),
    "Rms_kg_s": (r"\bR\s*ms\b|mechanical resistance", {}, 1.0),
    "Xmax_mm": (r"\bX\s*max\b|(?:max(?:imum)?\.? )?linear (?:excursion|displacement|travel)\b",
                {r"in\b|inch": 25.4, r"mm": 1.0}, 1.0),
    "sensitivity_dB": (r"sensitivity|\bSPL\b.*1\s*w|\bSPL\b.*2\.83", {}, 1.0),
    "nominal_impedance_ohm": (r"nominal impedance|impedance\s*\(nominal\)|\bZ\s*nom\b|^impedance\b", {}, 1.0),
    "power_aes_W": (r"\bAES\b|power handling|rated power|continuous power|\bRMS power|nominal power", {}, 1.0),
    "nominal_diameter_mm": (r"nominal (?:diameter|size)|overall diameter|^size\b", {r"in\b|inch|\"": 25.4, r"mm": 1.0}, 1.0),
    "cutout_diameter_mm": (r"cut-?\s*out(?: diameter)?|baffle hole", {r"in\b|inch|\"": 25.4, r"mm": 1.0}, 1.0),
    "mounting_depth_mm": (r"mounting depth|overall depth|^depth\b", {r"in\b|inch|\"": 25.4, r"mm": 1.0}, 1.0),
}
# fields where the raw number is usually in the library unit already (sanity ranges catch slips)
RANGES = {"Fs_Hz": (5, 5000), "Re_ohm": (0.5, 64), "Le_mH": (0.005, 20), "Qms": (0.3, 40), "Qes": (0.05, 5),
          "Qts": (0.05, 3), "Vas_L": (0.01, 3000), "Sd_cm2": (1, 5000), "Mms_g": (0.05, 2000),
          "Cms_mm_per_N": (0.001, 10), "Bl_Tm": (0.5, 100), "Rms_kg_s": (0.05, 50), "Xmax_mm": (0.1, 50),
          "sensitivity_dB": (60, 125), "nominal_impedance_ohm": (1, 64), "power_aes_W": (1, 20000),
          "nominal_diameter_mm": (20, 700), "cutout_diameter_mm": (20, 700), "mounting_depth_mm": (10, 500),
          "Mmd_g": (0.05, 2000)}


def pdf_text(path) -> str:
    from pypdf import PdfReader
    r = PdfReader(str(path))
    return "\n".join((pg.extract_text() or "") for pg in r.pages)


def _norm(s: str) -> str:
    return (s.replace("²", "2").replace("³", "3").replace("Ω", " ohm").replace("Ω", " ohm")
            .replace("×", "x").replace("–", "-").replace("—", "-").replace("\t", " "))


def parse_text(text: str) -> tuple[dict, dict]:
    """(record draft, evidence {key: matched line}) from datasheet text."""
    rec, ev = {}, {}
    lines = [_norm(ln).strip() for ln in text.splitlines() if ln.strip()]
    for i, ln in enumerate(lines):
        for key, (label, units, default) in FIELDS.items():
            if key in rec:
                continue
            m = re.search(label, ln, flags=re.IGNORECASE)
            if not m:
                continue
            candidates = [ln[m.end():]]
            if i + 1 < len(lines):  # value on the next line (table layouts)
                candidates.append(lines[i + 1])
            lo, hi = RANGES.get(key, (-1e9, 1e9))
            for rest in candidates:
                found = None
                # first number after the label that is plausible for this parameter
                # (skips test conditions such as "Sensitivity (2.83 V / 1 m) 97 dB")
                for mnum in re.finditer(NUM, rest):
                    val = float(mnum.group(1).replace(",", "."))
                    after = rest[mnum.end():mnum.end() + 14].lower()
                    factor = default
                    for urx, f in units.items():
                        if re.match(r"\s*\(?\s*(?:" + urx + ")", after, flags=re.IGNORECASE):
                            factor = f
                            break
                    val *= factor
                    if key == "Xmax_mm" and re.search(r"p-?p|peak.to.peak", ln, re.IGNORECASE):
                        val /= 2.0
                    if lo <= val <= hi:
                        found = val
                        break
                if found is not None:
                    rec[key] = round(found, 6)
                    ev[key] = ln[:120]
                    break
    return rec, ev


def guess_identity(text: str, path=None) -> dict:
    stem = Path(path).stem if path else ""
    makers = ["B&C", "18 Sound", "Faital", "Eminence", "Dayton", "SB Acoustics", "Seas", "Scan-Speak", "ScanSpeak",
              "Peerless", "Tymphany", "Celestion", "LaVoce", "BMS", "Beyma", "RCF", "JBL", "Precision Devices",
              "Fane", "Volt", "Purifi", "Audax", "Visaton", "Morel", "Wavecor", "Sica", "Ciare", "PRV"]
    low = text.lower()
    maker = next((m for m in makers if m.lower() in low), "")
    model = ""
    mm = re.search(r"\b(\d{1,2}\s?[A-Z]{1,5}\d{2,5}[A-Z0-9\-]*)\b", text)
    if mm:
        model = mm.group(1)
    return {"manufacturer": maker, "model": model or stem}


def import_datasheet(path) -> tuple[dict, dict]:
    """(draft record, evidence) for a PDF (or .txt) datasheet."""
    p = Path(path)
    text = pdf_text(p) if p.suffix.lower() == ".pdf" else p.read_text(encoding="utf-8", errors="ignore")
    rec, ev = parse_text(text)
    rec = {**guess_identity(text, p), "kind": "woofer", **rec,
           "source": f"Imported from datasheet {p.name}", "verified": False, "generic": False,
           "notes": "Imported automatically from the PDF datasheet: review every value."}
    return rec, ev
