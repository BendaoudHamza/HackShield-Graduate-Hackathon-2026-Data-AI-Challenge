"""Generate a replayable, offline demo using actual pipeline outputs."""
import argparse
import base64
from html import escape
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import perf_counter

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader

from vericlaim.pipeline import analyze_claim
from vericlaim.letter import draft_letter

ROOT = Path(__file__).resolve().parents[1]


def evaluation_summary():
    """Figures read from the test suite and the result files, never typed by hand."""
    import unittest

    tests = unittest.TestLoader().discover(str(ROOT / "tests")).countTestCases()
    parts = [f"<p><b>{tests} tests automatiques</b>."]
    claims = ROOT / "results" / "claims-evaluation.json"
    if claims.exists():
        report = json.loads(claims.read_text(encoding="utf-8"))
        parts[0] += (f" {report['perturbations_correct']}/{report['perturbations_total']} perturbations conformes"
                     " (pièce retirée, date modifiée, image illisible…).")
    parts[0] += "</p>"
    bench = ROOT / "results" / "fraud-benchmark.json"
    if bench.exists():
        test = json.loads(bench.read_text(encoding="utf-8"))["test"]
        point = test["at_pipeline_threshold"]
        def fr(value):
            return f"{value:.2f}".replace(".", ",")
        parts.append(
            f"<p><b>Fraude, {test['size']} dossiers de test</b> · précision {fr(point['precision'])}, "
            f"rappel {fr(point['recall'])} au seuil {fr(point['threshold'])}. "
            f"{round(point['false_positive_rate'] * 100)} % des dossiers honnêtes partent en revue, jamais en refus.</p>"
        )
    return "".join(parts)


def build(out):
    out.mkdir(parents=True, exist_ok=True)
    sample = Image.new("RGB", (1450, 820), "white")
    draw = ImageDraw.Draw(sample)
    for y, size, line in [
        (55, 26, "DOCUMENT SYNTHETIQUE  /  DEV-001"),
        (150, 62, "Devis de reparation"),
        (290, 38, "Vehicule: modele fictif VC-01"),
        (380, 38, "Zone: aile et portiere avant gauche"),
        (485, 44, "Date du devis: 18/11/2026"),
        (600, 50, "Montant total TTC: 1850 EUR"),
    ]:
        draw.text((70, y), line, font=ImageFont.load_default(size=size), fill="#182e3c")
    pdf = out / "devis-scanne.pdf"
    sample.save(pdf, resolution=180)
    assert not PdfReader(pdf).pages[0].extract_text().strip()
    with TemporaryDirectory() as temp:
        data = Path(temp) / "data"
        for folder in ("sample-claim", "synthetic-dataset"):
            shutil.copytree(ROOT / "data" / folder, data / folder)
        dataset = data / "synthetic-dataset"
        path = dataset / "claims.json"
        claims = json.loads(path.read_text(encoding="utf-8"))
        claim = next(c for c in claims if c["claim_id"] == "CLM-SYN-001")
        claim["attachments"] = ["../sample-claim/devis-scanne.pdf" if p.endswith("repair-estimate.txt") else p for p in claim["attachments"]]
        shutil.copyfile(pdf, data / "sample-claim" / pdf.name)
        path.write_text(json.dumps(claims), encoding="utf-8")
        results = []
        for key, identifier in (("scan", "CLM-SYN-001"), ("fraude", "CLM-SYN-003")):
            start = perf_counter()
            result = analyze_claim(dataset, identifier)
            result["elapsed_ms"] = round((perf_counter() - start) * 1000, 1)
            (out / (key + ".json")).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            results.append(result)
    scan, fraud = results
    letters = {}
    for key, result in (("scan", scan), ("fraude", fraud)):
        letter = draft_letter(result)
        (out / (key + "-lettre.txt")).write_text(letter, encoding="utf-8")
        paragraphs = letter.split("\n---\n", 1)[0].split("\n\n")
        letters[key] = "".join("<p>" + escape(p).replace("\n", "<br>") + "</p>" for p in paragraphs)
    sd, fd = scan["decision"], fraud["decision"]
    ev = {x["evidence_id"]: x for x in scan["evidence_store"]["evidences"]}
    doc = ev["ev-doc-repair-estimate"]["attributes"]
    assert doc["ocr_pages"] == [1] and sd["eligible_amount_eur"] == 1550
    assert fd["route"] == "fraud_review"
    image = io.BytesIO()
    sample.thumbnail((880, 500))
    sample.save(image, format="PNG")
    uri = "data:image/png;base64," + base64.b64encode(image.getvalue()).decode()
    def citations(decision):
        return " ".join("<code>" + escape(c) + "</code>" for c in decision["citations"])
    signals = "".join("<li>" + escape(s) + "</li>" for s in fd["fraud_signals"])
    metrics = json.loads((ROOT / "results/vehide-validation.json").read_text())
    yolo = json.loads((ROOT / "results/vehide-yolo-validation.json").read_text(encoding="utf-8"))
    slides = [
        ("VeriClaim", "Du devis à la décision", "<p>Deux dossiers automobiles synthétiques. Suivez une preuve depuis la pièce reçue jusqu’au montant accordé ou au motif de revue.</p><p><b>001</b> · Collision couverte avec devis scanné<br><b>003</b> · Déclaration et devis contradictoires</p>"),
        ("01 / Pièce reçue", "Lire un devis scanné", f'<img src="{uri}" alt="Devis synthétique, daté du 18 novembre 2026, montant de 1 850 EUR"><p>PDF sans couche texte · OCR page {doc["ocr_pages"][0]} · Date extraite {doc["estimate_date"]} · Total {doc["amount_eur"]:,} €</p>'.replace("1,850", "1 850")),
        ("02 / Arbitrage", "Une collision couverte", f'<div class="big">{sd["eligible_amount_eur"]:,} €</div><p>Devis de 1 850 € moins la franchise de 300 €. C-01 couvre la collision. C-05 applique la franchise.</p><p>Risque {sd["fraud_score"]:.2f} / 1 · Décision automatique</p>{citations(sd)}'.replace("1,550","1 550")),
        ("03 / Contradictions", "Pourquoi le dossier 003 part en revue", f'<p><b>Déclaration</b> · 25 novembre · 9 800 €<br><b>Devis</b> · 18 novembre · 1 850 €</p><ul>{signals}</ul><p>Score de risque {fd["fraud_score"]:.2f} / 1 · Couverture indéterminée · Revue spécialisée</p>{citations(fd)}'),
        ("04 / Évaluation", "Ce que montrent les tests", f'<p><b>{metrics["official_claims_correct"]}/4</b> décisions conformes sur les cas publics. Deux dossiers transmis à un gestionnaire.</p><p><b>40 photos VehiDE tenues à part</b> · 117 dommages annotés. Détecteur classique : 1 région juste sur 149. YOLOv8n affiné : {yolo["IoU_0.5"]["matched"]} justes sur {yolo["predicted_boxes"]} à IoU 0,50, soit {yolo["IoU_0.5"]["matched"]} dommages trouvés sur 117.</p><p>Le détecteur reste expérimental et ne décide de rien. Ses propositions demandent une vérification visuelle.</p>'),
    ]
    slides.insert(4, ("04 / Courriers", "Deux projets à valider",
        '<p>Rédaction depuis la décision et ses preuves. Validation par un gestionnaire avant envoi.</p>'
        + '<details open><summary>001 · Prise en charge</summary><article>' + letters["scan"] + '</article></details>'
        + '<details><summary>003 · Vérifications complémentaires</summary><article>' + letters["fraude"] + '</article></details>'
        + '<p><a href="scan-lettre.txt">Lettre 001 avec annexe interne</a> · <a href="fraude-lettre.txt">Lettre 003 avec annexe interne</a></p>'))
    slides[-1] = ("05 / Évaluation", slides[-1][1], slides[-1][2] + evaluation_summary())
    sections = "".join(f'<section><small>{k}</small><h1>{t}</h1>{body}</section>' for k,t,body in slides)
    html = """<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>VeriClaim · Démonstration</title><style>*{box-sizing:border-box}body{margin:0;background:#eef3f1;color:#142e35;font:clamp(17px,2vw,28px)/1.45 system-ui}main{max-width:1050px;margin:auto;padding:5vh 5vw 100px}section{display:none}section.active{display:block}small{color:#14685b;font-weight:700}h1{font-size:clamp(36px,5vw,70px);line-height:1.05;margin:.4em 0}.big{font-size:2.5em;font-weight:700;color:#14685b}code{display:inline-block;font-size:.58em;padding:4px 8px;margin:3px;background:#dae7e1}img{max-width:100%;max-height:40vh;border:1px solid #adbdb6}nav{position:fixed;bottom:0;background:#163b40;color:white;width:100%;padding:12px;display:flex;justify-content:center;align-items:center;gap:22px}button{font:inherit;font-size:18px;padding:7px 16px;border:0;border-radius:4px}button:disabled{opacity:.45}</style><main>""" + sections + """</main><nav><button id="prev">Précédent</button><span id="count"></span><button id="next">Suivant</button></nav><script>const pages=[...document.querySelectorAll('section')];let i=0;function show(n){i=Math.min(4,Math.max(0,n));pages.forEach((p,k)=>p.classList.toggle('active',k===i));document.getElementById('count').textContent=(i+1)+' / 5';prev.disabled=i===0;next.disabled=i===4;window.scrollTo(0,0)}prev.onclick=()=>show(i-1);next.onclick=()=>show(i+1);document.onkeydown=e=>{if(e.key==='ArrowRight')show(i+1);if(e.key==='ArrowLeft')show(i-1)};show(0)</script></html>"""
    html = html.replace("Math.min(4,", "Math.min(pages.length-1,").replace("+' / 5'", "+' / '+pages.length").replace("i===4", "i===pages.length-1")
    html = html.replace("</style>", "article{font-size:18px;line-height:1.5;padding:12px 24px;background:white}summary{cursor:pointer;font-weight:700;padding:12px 0}details{margin:12px 0}a{color:#14685b}</style>")
    (out / "demo.html").write_text(html, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("demo-results"))
    build(parser.parse_args().output)
