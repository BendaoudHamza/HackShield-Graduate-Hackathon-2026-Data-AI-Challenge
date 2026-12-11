<div class="cover-lite">
  <div class="kicker">HackShield Graduate Hackathon 2026 &middot; Data &amp; AI &middot; Team singularity</div>
  <h1>VeriClaim</h1>
  <p class="sub">Du dossier de sinistre &agrave; une d&eacute;cision tra&ccedil;able.</p>
  <div class="meta">
    <span>ayoub bounader &middot; ahmed bounadar</span>
    <span>11 d&eacute;cembre 2026 &middot; BRANCH_singularity</span>
    <span>Donn&eacute;es synth&eacute;tiques</span>
  </div>
</div>

<h2 class="no-break"><span class="num">01 &middot; Objectif</span>Un moteur de d&eacute;cision, pas un chatbot</h2>

<p class="lead">VeriClaim re&ccedil;oit un dossier de sinistre automobile &mdash; formulaire,
devis, images, d&eacute;claration audio optionnelle &mdash; et produit une d&eacute;cision
<b>tra&ccedil;able</b> : couvert, non couvert, ou revue humaine / fraude. Chaque conclusion
cite un identifiant de preuve existant ; une citation invalide fait rejeter la
d&eacute;cision.</p>

<div class="kpi-grid">
  <div class="kpi"><b>4/4</b><span>cas officiels</span><small>couvert, revue humaine, revue fraude, exclusion</small></div>
  <div class="kpi teal"><b>40/40</b><span>benchmark held-out</span><small>8 sc&eacute;narios &times; 5 dossiers</small></div>
  <div class="kpi blue"><b>0</b><span>citation invalide</span><small>chaque preuve et clause existe</small></div>
  <div class="kpi amber"><b>229</b><span>tests automatis&eacute;s</span><small>agents, fraude, intake, API, portail</small></div>
</div>

<div class="two-col">
  <div class="card">
    <span class="tag">Le probl&egrave;me</span>
    <h3>Un dossier n'est pas un texte</h3>
    <p>Le difficile n'est pas de lire un document : c'est de rendre chaque conclusion
    <b>v&eacute;rifiable</b> &agrave; travers un formulaire, un PDF, une photo et une note
    vocale, tout en gardant une d&eacute;cision reproductible et &eacute;quitable. Un
    paragraphe fluide mais non tra&ccedil;able est un risque, pas une automatisation.</p>
  </div>
  <div class="card">
    <span class="tag">La r&eacute;ponse</span>
    <h3>S&eacute;parer la lecture de la d&eacute;cision</h3>
    <p>Les sp&eacute;cialistes &eacute;crivent des preuves typ&eacute;es. L'arbitre ne voit
    <b>que l'EvidenceStore</b>, jamais les pi&egrave;ces brutes. Une table de r&egrave;gles
    d&eacute;terministe d&eacute;cide la couverture et le routage ; un validateur &agrave;
    trois niveaux rejette les citations invent&eacute;es et r&eacute;g&eacute;n&egrave;re la
    narration.</p>
  </div>
</div>

<div class="callout teal">
  <b>La phrase &agrave; retenir.</b> Un dossier arrive, quatre sp&eacute;cialistes
  extraient les preuves, le contrat et la fraude raisonnent sur ces preuves, et le moteur
  paie, refuse ou envoie le dossier &agrave; un humain avec une explication d&eacute;fendable
  et des preuves cliquables.
</div>

<h2><span class="num">02 &middot; Fonctionnement</span>Quatre lecteurs, un langage commun</h2>

<div class="steps">
  <div class="step"><div class="n">1</div><b>Validation</b><span>Pi&egrave;ces obligatoires, types, qualit&eacute; ; erreurs typ&eacute;es, jamais de crash silencieux.</span></div>
  <div class="step"><div class="n">2</div><b>Sp&eacute;cialistes</b><span>Formulaire, documents, images, audio &mdash; en parall&egrave;le, chacun &eacute;crit dans l'EvidenceStore.</span></div>
  <div class="step"><div class="n">3</div><b>Audit + contrat</b><span>Coh&eacute;rence dates/montants/zones ; clauses BM25 ; six signaux de fraude pond&eacute;r&eacute;s.</span></div>
  <div class="step"><div class="n">4</div><b>Arbitre aveugle</b><span>R&egrave;gles d&eacute;terministes ; citations valid&eacute;es ; lettre et d&eacute;cision s&eacute;rialisables.</span></div>
</div>

<div class="arch" style="padding:3.5mm 3mm">
  <div class="arch-row">
    <div class="node input" style="width:45mm"><strong>Dossier</strong><small>formulaire &middot; devis &middot; images &middot; audio</small></div>
    <div class="arch-arrow" style="margin:0 2mm">&rarr;</div>
    <div class="node" style="width:42mm"><strong>Validation</strong><small>erreurs typ&eacute;es</small></div>
    <div class="arch-arrow" style="margin:0 2mm">&rarr;</div>
    <div class="node"><strong>4 agents</strong><small>preuves</small></div>
    <div class="arch-arrow" style="margin:0 2mm">&rarr;</div>
    <div class="node green" style="width:38mm"><strong>EvidenceStore</strong><small>IDs &middot; confiance</small></div>
    <div class="arch-arrow" style="margin:0 2mm">&rarr;</div>
    <div class="node core" style="width:42mm"><strong>Arbitre</strong><small>r&egrave;gles + citations</small></div>
  </div>
</div>

<table>
  <thead><tr><th style="width:15%">Modalit&eacute;</th><th style="width:28%">Entr&eacute;e</th><th style="width:30%">Technologie</th><th style="width:27%">Preuve produite</th></tr></thead>
  <tbody>
    <tr><td><b>Formulaire</b></td><td><code>claim.json</code> : sinistre, montant, police</td><td>Contrats Pydantic, validation typ&eacute;e</td><td><code>ev-form-*</code> &mdash; 6 entr&eacute;es</td></tr>
    <tr><td><b>Documents</b></td><td>Devis texte, PDF, scan</td><td>Parseur FR/EN, pypdf, RapidOCR, pypdfium2</td><td><code>ev-pdf-*</code> &mdash; montant 3/3, date 3/3</td></tr>
    <tr><td><b>Images</b></td><td>Dessins SVG, photos</td><td>G&eacute;om&eacute;trie + YOLO11n 7 classes / public 2 classes</td><td><code>ev-image-*</code> &mdash; 3 entr&eacute;es</td></tr>
    <tr><td><b>Audio</b></td><td>D&eacute;claration fran&ccedil;aise (TTS)</td><td>Whisper <code>base</code>, CPU, PyAV &lt; 13</td><td><code>ev-audio-*</code> &mdash; 4 entr&eacute;es</td></tr>
  </tbody>
</table>

<div class="callout">
  <b>La fronti&egrave;re des preuves.</b> L'arbitre ne re&ccedil;oit que l'EvidenceStore, les
  clauses et les r&eacute;sum&eacute;s. Un test supprime toutes les pi&egrave;ces brutes et
  rejoue la d&eacute;cision : le r&eacute;sultat est identique.
</div>

<h3>Ce qui a &eacute;t&eacute; livr&eacute;</h3>
<div class="three-col">
  <div class="card">
    <h4>4 modalit&eacute;s</h4>
    <p>Formulaire, documents (texte/PDF/scan OCR), images (SVG + d&eacute;tecteur de
    photos), audio (Whisper base).</p>
  </div>
  <div class="card">
    <h4>Intake produit</h4>
    <p>D&eacute;p&ocirc;t d'un dossier ou d'un ZIP, lot, t&eacute;l&eacute;chargements
    JSON / lettre / CSV / audit ZIP, portail de revue.</p>
  </div>
  <div class="card">
    <h4>Mesures honn&ecirc;tes</h4>
    <p>229 tests, 4/4, 9/9, 40/40, 400 images VehiDE, comparaison &agrave; un mod&egrave;le
    public et r&eacute;sultat n&eacute;gatif document&eacute;.</p>
  </div>
</div>


<h2><span class="num">03 &middot; R&eacute;sultats</span>Ce qui est mesur&eacute;, et ce que cela prouve</h2>

<table>
  <thead><tr><th>Cas officiel</th><th>Attendu</th><th>D&eacute;cision</th><th>Routage</th><th class="num">Fraude</th><th class="num">Montant</th></tr></thead>
  <tbody>
    <tr><td>CLM-SYN-001</td><td>couvert, franchise</td><td class="ok">covered</td><td>automatic</td><td class="num">0,05</td><td class="num">1 550 &euro;</td></tr>
    <tr><td>CLM-SYN-002</td><td>revue humaine</td><td class="ok">undetermined</td><td>human_review</td><td class="num">0,05</td><td class="num">0 &euro;</td></tr>
    <tr><td>CLM-SYN-003</td><td>revue fraude</td><td class="ok">undetermined</td><td>fraud_review</td><td class="num">0,64</td><td class="num">0 &euro;</td></tr>
    <tr><td>CLM-SYN-004</td><td>non couvert</td><td class="ok">not_covered</td><td>automatic</td><td class="num">0,05</td><td class="num">0 &euro;</td></tr>
  </tbody>
</table>

<figure>
  <img src="assets/chart-benchmark-light.png" alt="Benchmark 40 dossiers">
  <figcaption><b>Figure 1.</b> Benchmark de 40 dossiers g&eacute;n&eacute;r&eacute;s : 40/40
  d&eacute;cisions et routages, 0 paiement automatique non s&ucirc;r, 0 citation invalide.
  Le score de fraude seul ne capte pas les cinq montants falsifi&eacute;s : la contradiction
  de coh&eacute;rence les route vers la revue fraude.</figcaption>
</figure>

<div class="two-col">
  <figure>
    <img src="assets/chart-vehide-detection-light.png" alt="D&eacute;tection VehiDE">
    <figcaption><b>Figure 2.</b> D&eacute;tection sur 400 images de validation VehiDE.
    Mod&egrave;le maison 7 classes : 304/400 &agrave; 0,15 ; mod&egrave;le public 2 classes :
    391/400 &agrave; 0,15.</figcaption>
  </figure>
  <div class="card">
    <h3>Ce que le benchmark ne prouve pas</h3>
    <ul>
      <li>Le rappel du score de fraude &agrave; 0,60 est 0/0 sur le benchmark : le routage
      vient de la contradiction, pas du score.</li>
      <li>Les m&eacute;triques de fraude sur 4 cas d&eacute;montrent le m&eacute;canisme,
      pas une g&eacute;n&eacute;ralisation.</li>
      <li>VehiDE n'a pas de classe &laquo; propre &raquo; : les faux positifs photo ne sont
      pas mesurables.</li>
      <li>L'audio de d&eacute;monstration est du TTS, pas un enregistrement client.</li>
    </ul>
  </div>
</div>

<h2><span class="num">04 &middot; Limites et reproduction</span>Ce qui reste &agrave; faire, sans le cacher</h2>

<div class="two-col">
  <div class="card">
    <h3>Limites assum&eacute;es</h3>
    <ul>
      <li>Pas de segmentation de pi&egrave;ces : les photos ne localisent pas la zone.</li>
      <li>Pas de classe propre dans VehiDE : faux positifs photo non mesur&eacute;s.</li>
      <li>Audio fran&ccedil;ais uniquement, TTS, pas de v&eacute;rification du locuteur.</li>
      <li>PDF multipages scann&eacute;s rendus page &agrave; page ; pas de reconstruction de
      tableaux.</li>
      <li>Portail et API locaux : pas d'authentification ni de r&eacute;tention.</li>
      <li>Pas encore de vid&eacute;o de 5 &agrave; 8 minutes ; slides et script existent.</li>
    </ul>
  </div>
  <div class="card">
    <h3>&Eacute;thique et donn&eacute;es</h3>
    <ul>
      <li>La fraude est un <b>indice de revue</b>, jamais une accusation automatique.</li>
      <li>Aucun attribut prot&eacute;g&eacute; ; identit&eacute;s fictives.</li>
      <li>Chaque d&eacute;cision montre les preuves et la clause ; un humain peut
      d&eacute;saccord.</li>
      <li>Licences tierces dans <code>THIRD_PARTY_LICENSES.md</code> ; Ultralytics
      AGPL-3.0 en inf&eacute;rence locale.</li>
      <li>D&eacute;monstration hors ligne ; aucune donn&eacute;e client ne sort.</li>
    </ul>
  </div>
</div>

<h3>Reproduire</h3>
<pre>cd vericlaim
python -m venv .venv &amp;&amp; source .venv/bin/activate
pip install -e ".[dev,ocr,audio,demo]"
vericlaim eval
python scripts/run_e2e_checks.py
pytest -q
streamlit run demo/app.py</pre>

<div class="callout teal">
  <b>Conclusion.</b> VeriClaim d&eacute;montre la cha&icirc;ne compl&egrave;te
  &mdash; validation, quatre modalit&eacute;s, EvidenceStore, clauses, fraude, arbitre
  aveugle, revue humaine &mdash; avec des preuves, des tests et des chiffres reproductibles.
  Les limites sont document&eacute;es ; la prochaine &eacute;tape est la segmentation de
  pi&egrave;ces et un acc&egrave;s authentifi&eacute;.
</div>

<div class="footer">
  <span><b>VeriClaim</b> &middot; Team singularity &middot; HackShield Graduate Hackathon 2026</span>
  <span>R&eacute;sum&eacute; ex&eacute;cutif &middot; donn&eacute;es synth&eacute;tiques</span>
</div>
