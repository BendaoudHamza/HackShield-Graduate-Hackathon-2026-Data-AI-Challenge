from __future__ import annotations
from pathlib import Path
from typing import Any
import re
import pymupdf as fitz


def _quality(text: str) -> dict[str, Any]:
    chars = len(text)
    alnum = sum(c.isalnum() for c in text)
    replacement = text.count("�")
    words = re.findall(r"\w+", text, flags=re.UNICODE)
    score = 0.0 if chars == 0 else max(0.0, min(1.0, (alnum / chars) * min(1.0, len(words) / 25) * (1 - replacement / max(chars, 1))))
    flags=[]
    if not text.strip(): flags.append("empty_page")
    if chars < 30: flags.append("very_short_text")
    if replacement: flags.append("replacement_characters")
    return {"character_count": chars, "word_count": len(words), "alphanumeric_ratio": round(alnum/max(chars,1),4), "quality_score": round(score,4), "flags": flags}


def extract_document(path: str | Path, *, enable_ocr: bool = True, min_text_chars: int = 35) -> dict[str, Any]:
    """Extract PDF or plain text; all references are relative to the input document.

    OCR requires Tesseract installed on the OS plus `pip install .[ocr]`.
    """
    p=Path(path)
    if not p.exists():
        return {"document": p.name, "status":"invalid_input", "pages":[], "errors":[f"File not found: {p}"]}
    suffix=p.suffix.lower()
    pages=[]
    if suffix == ".pdf":
        try: doc=fitz.open(p)
        except Exception as e: return {"document":p.name,"status":"extraction_failed","pages":[],"errors":[str(e)]}
        for i,page in enumerate(doc):
            text=page.get_text("text") or ""
            method="pymupdf"
            if len(text.strip()) < min_text_chars and enable_ocr:
                try:
                    import pytesseract
                    from PIL import Image
                    import io
                    pix=page.get_pixmap(matrix=fitz.Matrix(2,2), alpha=False)
                    image=Image.open(io.BytesIO(pix.tobytes("png")))
                    ocr=pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT, config="--psm 6")
                    text=" ".join(t for t in ocr["text"] if t.strip())
                    method="tesseract_ocr"
                    confs=[float(c)/100 for c in ocr.get("conf",[]) if str(c).strip() not in ("-1","")]
                    ocr_conf=round(sum(confs)/len(confs),4) if confs else None
                except (ImportError, Exception) as e:
                    ocr_conf=None
                    method="pymupdf_ocr_unavailable"
                else: pass
            else: ocr_conf=None
            blocks=[]
            for block in page.get_text("blocks"):
                if len(block)>4 and str(block[4]).strip():
                    blocks.append({"bbox":[round(float(x),2) for x in block[:4]],"text":str(block[4]).strip()})
            pages.append({"page":i+1,"text":text.strip(),"method":method,"ocr_confidence":ocr_conf,"blocks":blocks,"quality":_quality(text)})
        doc.close()
    elif suffix in {".txt", ".md"}:
        text=p.read_text(encoding="utf-8",errors="replace")
        pages=[{"page":1,"text":text,"method":"plain_text","ocr_confidence":None,"blocks":[],"quality":_quality(text)}]
    else:
        return {"document":p.name,"status":"invalid_input","pages":[],"errors":[f"Unsupported file type: {suffix}"]}
    all_text="\n".join(x["text"] for x in pages)
    bad=[x for x in pages if x["quality"]["quality_score"] < 0.15]
    status="low_quality" if not all_text.strip() or len(bad)==len(pages) else "success"
    return {"document":p.name,"status":status,"page_count":len(pages),"text":all_text,"pages":pages,"quality":{"low_quality_pages":[x["page"] for x in bad],"mean_score":round(sum(x["quality"]["quality_score"] for x in pages)/max(len(pages),1),4)},"errors":[] if status=="success" else ["Text absent or quality too low; review source/OCR."]}
