<div class="cover">
  <div class="cover-top">
    <span>HackShield Graduate Hackathon 2026 &middot; Data &amp; AI</span>
    <span><b>Équipe singularity</b> &middot; AXA GBS Maroc</span>
  </div>
  <h1>VeriClaim</h1>
  <div class="rule"></div>
  <p class="sub">Du dossier de sinistre à une décision défendable.</p>
  <p class="lede">Un prototype multimodal et fondé sur les preuves pour le tri des sinistres
  automobiles : quatre spécialistes, un EvidenceStore typé, un arbitre aveugle et une
  décision qui cite chaque fait et chaque clause utilisés.</p>
  <div class="metrics">
    <div class="metric"><b>4/4</b><span>cas officiels</span></div>
    <div class="metric"><b>40/40</b><span>dossiers externes</span></div>
    <div class="metric"><b>0</b><span>citation invalide</span></div>
    <div class="metric"><b>229</b><span>tests automatisés</span></div>
  </div>
  <div class="meta">
    <span>ayoub bounader &middot; ahmed bounadar</span>
    <span>11 décembre 2026 &middot; branche <b>BRANCH_singularity</b></span>
    <span>Données synthétiques &middot; prototype de recherche</span>
  </div>
</div>

<h2><span class="num">01 &middot; Résumé exécutif</span>Un tri de sinistres auditable, pas un chatbot</h2>

<p class="lead">VeriClaim reçoit un dossier de sinistre automobile &mdash; un formulaire, un
devis de réparation, des images de dommages et une déclaration audio optionnelle &mdash; et
le transforme en une <b>décision traçable</b> : couvert, non couvert, ou transmis à une
revue humaine ou fraude. La décision porte un score de fraude, une confiance, un montant
éligible, un projet de lettre et des citations vers des identifiants de preuve qui existent
dans le dossier.</p>

<div class="kpi-grid">
  <div class="kpi"><b>4/4</b><span>cas officiels</span><small>couvert, revue humaine, revue fraude, exclusion</small></div>
  <div class="kpi teal"><b>40/40</b><span>benchmark externe</span><small>8 scénarios &times; 5 dossiers ; 0 paiement non sûr</small></div>
  <div class="kpi blue"><b>0</b><span>citation invalide</span><small>chaque preuve et clause citée existe</small></div>
  <div class="kpi amber"><b>229</b><span>tests automatisés</span><small>agents, fraude, arbitre, réception, API, portail</small></div>
</div>

<div class="two-col">
  <div class="card">
    <span class="tag">Le problème</span>
    <h3>Un dossier n'est pas un texte</h3>
    <p>Le difficile n'est pas de lire un document. C'est de rendre chaque conclusion
    <b>vérifiable</b> à travers un formulaire, un PDF, une photographie et une note vocale,
    tout en gardant une décision reproductible et un traitement équitable. Un paragraphe
    fluide mais non traçable est un risque, pas une automatisation.</p>
  </div>
  <div class="card">
    <span class="tag">La réponse</span>
    <h3>Séparer la lecture de la décision</h3>
    <p>Les spécialistes ne lisent que leur propre matériel et écrivent des preuves typées.
    L'arbitre ne voit <b>que l'EvidenceStore</b>, jamais les pièces brutes. Une table de
    règles déterministe décide la couverture et le routage ; un validateur à trois niveaux
    rejette les citations inventées et régénère la narration. Le modèle peut écrire, mais
    il ne peut pas inventer un fait.</p>
  </div>
</div>

<div class="callout teal">
  <b>L'histoire en une phrase.</b> Un dossier arrive, quatre spécialistes extraient les
  preuves, le contrat et la fraude raisonnent sur ces preuves, et le moteur paie, refuse ou
  envoie le dossier à un humain avec une explication défendable et des preuves cliquables.
</div>

<h3>Ce qui est nouveau dans cette itération</h3>
<div class="three-col">
  <div class="card">
    <h4>Intake produit</h4>
    <p>Déposer un dossier ou un ZIP, valider, inspecter la décision et télécharger le JSON,
    la lettre, le CSV de preuves et le ZIP d'audit complet. Quatre modes : démo, dépôt,
    évaluation, revue.</p>
  </div>
  <div class="card">
    <h4>Modèle vision maison</h4>
    <p>Un YOLO11n 7 classes entraîné sur 2 500 images VehiDE, comparé honnêtement à un
    modèle public 2 classes, avec une étude de seuil et un résultat d'entraînement négatif
    documenté.</p>
  </div>
  <div class="card">
    <h4>Vraie chaîne multimodale</h4>
    <p>Whisper <code>base</code> pour les déclarations françaises, RapidOCR pour les devis
    scannés, géométrie SVG et détection photo. 16 entrées de preuve dans les dossiers démo
    et vocal.</p>
  </div>
</div>

<div class="toc four">
  <div><span>01 &middot; Résumé</span><span>&rarr;</span></div>
  <div><span>02 &middot; Brief</span><span>&rarr;</span></div>
  <div><span>03 &middot; Architecture</span><span>&rarr;</span></div>
  <div><span>04 &middot; Preuves</span><span>&rarr;</span></div>
  <div><span>05 &middot; Produit</span><span>&rarr;</span></div>
  <div><span>06 &middot; Fraude</span><span>&rarr;</span></div>
  <div><span>07 &middot; Évaluation</span><span>&rarr;</span></div>
  <div><span>08 &middot; Vision</span><span>&rarr;</span></div>
  <div><span>09 &middot; Ingénierie</span><span>&rarr;</span></div>
  <div><span>10 &middot; Limites</span><span>&rarr;</span></div>
  <div><span>11 &middot; Démo</span><span>&rarr;</span></div>
</div>

<h2><span class="num">02 &middot; Le brief</span>Ce que le jury a demandé, et ce qui est réellement livré</h2>

<p class="lead">Le challenge demande un prototype qui transforme un dossier de sinistre en
une décision exploitable et vérifiable. Il recommande explicitement une chaîne complète et
mesurée plutôt qu'une couverture superficielle de toutes les modalités. Le tableau ci-dessous
relie chaque exigence à la mise en œuvre et à la preuve qu'un évaluateur peut inspecter.</p>

<table>
  <thead><tr><th style="width:27%">Exigence du brief</th><th style="width:43%">Mise en œuvre</th><th style="width:30%">Preuve</th></tr></thead>
  <tbody>
    <tr><td><b>Recevoir et valider un dossier</b></td><td>Chargement de dossier, matérialisation des dépôts, erreurs typées (<code>invalid_input</code>, <code>low_quality</code>, <code>extraction_failed</code>), neuf perturbations</td><td>9/9 comportements ; <code>tests/test_ingest.py</code>, <code>tests/test_intake.py</code></td></tr>
    <tr><td><b>Analyser au moins deux modalités</b></td><td>Quatre : formulaire, documents (texte/PDF/scan OCR), images (géométrie SVG + détecteur photo), audio (Whisper <code>base</code>)</td><td>Dossiers démo et vocal ; <code>results/evidence-summary.json</code></td></tr>
    <tr><td><b>Écrire un EvidenceStore</b></td><td>Identifiants typés, source, confiance, conclusion ; IDs dupliqués rejetés ; contrat JSON</td><td><code>contracts/evidence-store.schema.json</code>, <code>src/vericlaim/contracts/evidence.py</code></td></tr>
    <tr><td><b>Retrouver les clauses et citer les preuves</b></td><td>Récupération BM25, rerank dense optionnel, validateur de citations à trois niveaux avec rejet/régénération</td><td>0 citation invalide ; <code>results/example-decision.json</code> ; <code>tests/test_evidence.py</code></td></tr>
    <tr><td><b>Score de fraude explicable</b></td><td>Six signaux pondérés, force et IDs de preuve par signal, seuils 0,30/0,60, jamais une accusation</td><td><code>results/METRICS.md</code> ; <code>src/vericlaim/fraud/</code> ; figure 3</td></tr>
    <tr><td><b>Décider ou router vers un humain</b></td><td>Table de règles déterministe, priorité à la couverture, automatique / revue humaine / revue fraude</td><td>4/4 routes officielles ; <code>tests/test_pipeline.py</code></td></tr>
    <tr><td><b>Gérer un cas manquant, contradictoire ou invalide</b></td><td>Devis manquant, date hors police, image corrompue, montant falsifié, sortie modèle invalide, modèle indisponible, devis scanné, injection de consigne, sinistre hors domaine</td><td><code>python scripts/run_e2e_checks.py</code> : 8/8 ; 9/9 perturbations</td></tr>
    <tr><td><b>Démontrer, tester et mesurer</b></td><td>CLI, FastAPI, portail Streamlit, 229 tests, benchmark de 40 dossiers, évaluation VehiDE de 400 images</td><td><code>results/</code>, <code>report/</code>, <code>pytest -q</code></td></tr>
    <tr><td><b>Documenter les choix, limites, latence, coût</b></td><td>Ce rapport ; README ; version française ; script de démo ; licences</td><td><code>report/</code>, <code>docs/</code>, <code>THIRD_PARTY_LICENSES.md</code></td></tr>
  </tbody>
</table>

<h3 class="page-start">Notation, ambition et checklist de rendu</h3>

<div class="two-col">
  <div class="card">
    <h3>Comment le travail est noté</h3>
    <table class="compact">
      <tbody>
        <tr><td>Fonctionnement et complétude</td><td class="num">25</td></tr>
        <tr><td>Approche multimodale</td><td class="num">20</td></tr>
        <tr><td>Qualité fraude et décision</td><td class="num">15</td></tr>
        <tr><td>Rigueur des mesures</td><td class="num">15</td></tr>
        <tr><td>Traçabilité et explicabilité</td><td class="num">10</td></tr>
        <tr><td>Code et documentation</td><td class="num">10</td></tr>
        <tr><td>Présentation et démo</td><td class="num">5</td></tr>
        <tr><td><b>Total</b></td><td class="num"><b>100</b></td></tr>
      </tbody>
    </table>
  </div>
  <div class="card dark">
    <h3>Niveau d'ambition : avancé</h3>
    <p>Le brief décrit trois niveaux. Le niveau de base est une modalité et une décision
    simple. Le niveau intermédiaire est deux modalités, un EvidenceStore, un RAG contractuel,
    un score de fraude et un cas de revue. Le niveau avancé ajoute une chaîne multimodale,
    une orchestration parallèle, un arbitre aveugle et un portail de revue.</p>
    <p><b>VeriClaim implémente le niveau avancé</b> et ajoute une couche de réception
    fonctionnelle, le traitement par lot, les téléchargements et un tableau de bord
    d'évaluation pour que la chaîne soit réellement utilisable de bout en bout.</p>
  </div>
</div>

<div class="callout amber">
  <b>Ce que le brief n'exige pas.</b> Un site client, une authentification, un service hébergé
  ou une décision d'assurance réelle. Il exige un prototype complet, mesuré et vérifiable.
  Nous avons construit le moteur d'abord, puis la surface produit autour ; l'UI est une
  démonstration et une console de revue, pas un système de production.
</div>

<h3>Checklist de rendu</h3>
<table class="compact">
  <thead><tr><th style="width:34%">Livrable</th><th style="width:44%">Où il se trouve</th><th style="width:22%">Statut</th></tr></thead>
  <tbody>
    <tr><td>Dépôt lisible et installation</td><td><code>README.md</code>, <code>pyproject.toml</code></td><td class="ok">fait</td></tr>
    <tr><td>Exécutable sur un dossier complet</td><td>CLI, API, portail ; dossiers démo et vocal</td><td class="ok">fait</td></tr>
    <tr><td>Contrat EvidenceStore</td><td><code>contracts/evidence-store.schema.json</code></td><td class="ok">fait</td></tr>
    <tr><td>Décision avec citations vérifiables</td><td><code>results/example-decision.json</code></td><td class="ok">fait</td></tr>
    <tr><td>Score de fraude et signaux</td><td><code>results/METRICS.md</code>, onglet Fraude du portail</td><td class="ok">fait</td></tr>
    <tr><td>Cas d'erreur et de revue humaine</td><td>CLM-SYN-002/003, neuf perturbations</td><td class="ok">fait</td></tr>
    <tr><td>Protocole d'évaluation et chiffres</td><td>Ce rapport, <code>results/</code></td><td class="ok">fait</td></tr>
    <tr><td>Limites, coût, latence, risques</td><td>Section 10</td><td class="ok">fait</td></tr>
    <tr><td>Présentation de 5 à 8 minutes</td><td><code>report/vericlaim-slides.pdf</code> (12 slides), <code>docs/demo-script.md</code></td><td class="ok">fait</td></tr>
    <tr><td>Aucune donnée personnelle ni secret</td><td>Pack synthétique ; <code>.env</code> ignoré ; contrôle de conformité</td><td class="ok">fait</td></tr>
  </tbody>
</table>

<h2><span class="num">03 &middot; Architecture</span>Lire et décider sont deux métiers différents</h2>

<p class="lead">Le coordinateur est du Python pur. Il décide les étapes, les reprises et les
états d'erreur. Les modèles de langage ne choisissent jamais le flux de contrôle ; ils
peuvent seulement écrire une narration sur des preuves déjà validées.</p>

<div class="arch">
  <div class="arch-row">
    <div class="node input" style="width:55mm"><strong>Dossier de sinistre</strong><small>formulaire &middot; devis &middot; images &middot; audio &middot; police</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-row">
    <div class="node" style="width:55mm"><strong>Validation</strong><small>pièces requises &middot; types &middot; qualité &middot; erreurs typées</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-label">Les spécialistes tournent en parallèle</div>
  <div class="arch-row">
    <div class="node"><strong>Agent formulaire</strong><small>champs JSON<br>dates &middot; montants</small></div>
    <div class="node"><strong>Agent documents</strong><small>texte &middot; PDF<br>scan OCR</small></div>
    <div class="node"><strong>Agent images</strong><small>géométrie SVG<br>détecteur photo</small></div>
    <div class="node"><strong>Agent audio</strong><small>Whisper base<br>date &middot; montant &middot; zone</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-row">
    <div class="node green" style="width:72mm"><strong>EvidenceStore</strong><small>IDs stables &middot; source &middot; confiance &middot; conclusion</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-row">
    <div class="node" style="width:55mm"><strong>Audit de cohérence</strong><small>dates &middot; montants &middot; zones &middot; pièces requises</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-split">
    <div class="arch-side">
      <div class="arch-label">Raisonnement contrat</div>
      <div class="node"><strong>Récupération BM25</strong><small>rerank dense optionnel</small></div>
      <div class="arch-arrow">&darr;</div>
      <div class="node"><strong>Citations de clauses</strong><small>C-01 &hellip; C-05</small></div>
    </div>
    <div class="arch-side">
      <div class="arch-label">Fraude</div>
      <div class="node"><strong>Six signaux pondérés</strong><small>montant &middot; gravité &middot; circonstances &middot; antidatage &middot; retard &middot; zone</small></div>
      <div class="arch-arrow">&darr;</div>
      <div class="node"><strong>Score + bande</strong><small>seuils 0,30 / 0,60</small></div>
    </div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-row">
    <div class="node core" style="width:80mm"><strong>Arbitre aveugle</strong><small>EvidenceStore + clauses uniquement &middot; les règles gagnent &middot; citations validées</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-row">
    <div class="node input" style="width:55mm"><strong>Décision + lettre</strong><small>couvert &middot; non couvert &middot; indéterminé</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-row">
    <div class="node green"><strong>Automatique</strong><small>payer / refuser</small></div>
    <div class="node" style="border-color:#b45309"><strong>Revue humaine</strong><small>preuve manquante / ambiguïté</small></div>
    <div class="node" style="border-color:#b91c1c"><strong>Revue fraude</strong><small>contradiction / score élevé</small></div>
  </div>
</div>

<h3 class="page-start">Ce qui est déterministe, ce qui est probabiliste</h3>

<div class="two-col">
  <div class="card">
    <h3>Déterministe</h3>
    <ul>
      <li>Validation et états d'erreur typés</li>
      <li>Orchestration des spécialistes et reprises</li>
      <li>Règles de couverture, de fenêtre de police et d'éligibilité</li>
      <li>Poids, agrégation et bandes de fraude</li>
      <li>Validation des citations et modèle de lettre</li>
    </ul>
  </div>
  <div class="card">
    <h3>Probabiliste</h3>
    <ul>
      <li>Confiance d'extraction OCR / ASR / vision</li>
      <li>Rerank dense optionnel des clauses</li>
      <li>Narration LLM optionnelle (validée)</li>
      <li>Scores et seuils du détecteur photo</li>
      <li>Rien de probabiliste ne change une règle silencieusement</li>
    </ul>
  </div>
</div>

<div class="callout">
  <b>La frontière des preuves.</b> L'arbitre reçoit un brief sérialisé contenant uniquement
  l'EvidenceStore, les clauses retrouvées et les résumés calculés. Un test supprime toutes
  les pièces brutes et rejoue la décision ; le résultat est identique
  (<code>tests/test_arbiter_blind.py</code>). C'est cette propriété qui rend l'explication
  auditable.
</div>

<h3>Décisions de conception qui portent la traçabilité</h3>
<table>
  <thead><tr><th style="width:24%">Décision</th><th style="width:43%">Pourquoi elle compte</th><th style="width:33%">Conséquence</th></tr></thead>
  <tbody>
    <tr><td><b>Frontière des preuves</b></td><td>L'arbitre ne peut pas citer un fichier brut qu'il n'a pas vu comme preuve structurée.</td><td>Chaque phrase correspond à un ID stable ; le test d'arbitre aveugle est possible.</td></tr>
    <tr><td><b>Les règles gagnent</b></td><td>La couverture et le routage sont des décisions d'assurance, pas des tâches de génération.</td><td>Le LLM écrit la narration mais ne change pas la route.</td></tr>
    <tr><td><b>Erreurs typées</b></td><td>Une pièce manquante ou corrompue est un état, pas une exception qui cache le dossier.</td><td>Les neuf perturbations atteignent toutes un résultat sérialisable.</td></tr>
    <tr><td><b>LLM optionnel</b></td><td>Le prototype doit tourner hors ligne et de façon reproductible.</td><td>Aucune clé requise ; le repli est validé comme toute sortie.</td></tr>
  </tbody>
</table>

<h2><span class="num">04 &middot; Preuves multimodales</span>Quatre lecteurs, un langage commun</h2>

<p class="lead">Chaque spécialiste ne lit que le matériel correspondant à son rôle et écrit
la même forme de preuve. Le résultat est un store unique qu'un relecteur peut parcourir,
que la couche fraude peut exploiter et que la décision peut citer.</p>

<figure>
  <img src="assets/chart-evidence-mix-light-fr.png" alt="Composition de l'EvidenceStore par modalité">
  <figcaption><b>Figure 1.</b> Composition des preuves pour les dossiers démo et vocal. Les
  deux produisent 16 entrées ; le dossier vocal remplace une entrée formulaire par quatre
  entrées audio. Source : <code>results/evidence-summary.json</code>.</figcaption>
</figure>

<table>
  <thead><tr><th style="width:14%">Modalité</th><th style="width:25%">Entrée</th><th style="width:28%">Technologie</th><th style="width:33%">Preuve et comportement mesuré</th></tr></thead>
  <tbody>
    <tr><td><b>Formulaire</b></td><td><code>claim.json</code> : sinistre, montant, police, pièces</td><td>Contrats Pydantic ; validation typée ; lecture du carnet de polices</td><td><code>ev-form-*</code> ; six entrées dans le dossier démo. Un champ manquant ou contradictoire devient une erreur typée, jamais un défaut silencieux.</td></tr>
    <tr><td><b>Documents</b></td><td>Devis texte, PDF avec couche texte, image ou PDF scanné</td><td>Parseur français/anglais piloté par labels ; pypdf ; RapidOCR sur CPU ; pypdfium2 pour le rendu des pages</td><td><code>ev-pdf-*</code> ; montant 3/3, date 3/3 sur les cas labellisés. L'OCR répare les confusions numériques comme <code>185o</code> &rarr; <code>1850</code>.</td></tr>
    <tr><td><b>Images</b></td><td>Dessins SVG de dommages ; photos réelles optionnelles</td><td>Géométrie : overlays colorés, zones relatives à la carrosserie, gravité par ratio de surface. Photos : YOLO11n 7 classes maison ou modèle public 2 classes</td><td><code>ev-image-*</code> ; trois entrées dans la démo. Détecteur maison : mAP50 0,314, 304/400 images à 0,15. Baseline publique : 391/400 à 0,15.</td></tr>
    <tr><td><b>Audio</b></td><td>Déclaration vocale française optionnelle (MP3/WAV)</td><td>Whisper <code>base</code> via faster-whisper, CPU ; PyAV &lt; 13</td><td><code>ev-audio-transcript</code>, <code>ev-audio-incident-date</code>, <code>ev-audio-amount</code>, <code>ev-audio-zone</code> ; quatre entrées, confiance 0,70&ndash;0,85. La voix de démo est du TTS synthétique.</td></tr>
    <tr><td><b>Contrat</b></td><td>Contrat de police synthétique et carnet de polices</td><td>Registre de clauses ; BM25 ; rerank MiniLM multilingue optionnel</td><td><code>ev-policy-*</code> et clauses <code>C-01&hellip;C-05</code> ; chaque citation de décision est vérifiée contre le registre.</td></tr>
  </tbody>
</table>

<h3 class="page-start">Jeux de données, licences et périmètre</h3>

<div class="two-col">
  <div class="card">
    <h3>Jeux de données et licences</h3>
    <table class="compact">
      <thead><tr><th>Donnée</th><th>Licence</th><th>Usage</th></tr></thead>
      <tbody>
        <tr><td>Pack de sinistres synthétiques</td><td>Dépôt de départ</td><td>Démo, quatre cas officiels, polices, clauses</td></tr>
        <tr><td>VehiDE</td><td>Apache-2.0</td><td>Entraînement photo et validation 400 images ; images jamais commitées</td></tr>
        <tr><td>Modèle public 2 classes</td><td>Apache-2.0</td><td>Baseline de rappel ; poids téléchargés, jamais commités</td></tr>
        <tr><td>Whisper / faster-whisper</td><td>MIT / MIT</td><td>Transcription française locale</td></tr>
        <tr><td>Ultralytics YOLO</td><td>AGPL-3.0</td><td>Inférence locale uniquement ; revue de redistribution requise</td></tr>
      </tbody>
    </table>
  </div>
  <div class="card">
    <h3>Pourquoi quatre modalités</h3>
    <p>Le formulaire fournit les faits déclarés, le devis fournit le montant, les images
    fournissent les dommages observés et les zones, la voix fournit la narration réellement
    donnée par le client, et le contrat fournit la règle. L'audit de cohérence ne peut
    détecter une erreur de zone ou de montant que lorsque deux de ces sources se
    contredisent.</p>
    <p class="small muted">Tous les noms, polices, montants et événements sont fictifs.
    Aucune donnée personnelle ou client n'est utilisée.</p>
  </div>
</div>

<h3>Préparation des données et ce qui reste hors de Git</h3>
<table class="compact">
  <thead><tr><th style="width:30%">Jeu / artefact</th><th style="width:38%">Préparé localement</th><th style="width:32%">Politique du dépôt</th></tr></thead>
  <tbody>
    <tr><td>VehiDE complet</td><td>11 621 images d'entraînement annotées, 2 324 images de validation ; aucune classe « propre »</td><td>Jamais commité ; instructions dans <code>data/vehide/README.md</code></td></tr>
    <tr><td>Sous-ensemble d'entraînement équipe</td><td>2 500 entraînement / 400 validation, polygones VIA convertis en boîtes YOLO</td><td>Convertisseur et split commités ; images ignorées</td></tr>
    <tr><td>Échantillon public 2 classes</td><td>400 images de validation pour la nouvelle comparaison ; échantillon de contrôle initial de 30 images</td><td>JSON de métriques commité ; poids téléchargés, jamais commités</td></tr>
    <tr><td>Poids du détecteur équipe</td><td>YOLO11n, 7 classes, 20 époques, CPU</td><td>Poids ignorés ; scripts d'entraînement et d'évaluation commités</td></tr>
    <tr><td>État d'exécution et secrets</td><td><code>var/</code>, <code>.env</code>, clés fournisseur</td><td>Ignorés ; aucun secret suivi</td></tr>
  </tbody>
</table>

<div class="callout gray">
  <b>Confidentialité par construction.</b> Le projet n'a jamais besoin d'un vrai dossier
  client : le pack de démo est synthétique, la voix est du TTS et le jeu public n'est utilisé
  que localement pour l'évaluation du modèle. Un déploiement de production aurait encore
  besoin d'une politique de rétention et d'accès.
</div>

<h2><span class="num">05 &middot; Parcours produit</span>D'un dossier déposé à une décision téléchargeable</h2>

<p class="lead">La démo n'est pas une maquette d'écran : le même pipeline qui produit les
résultats commités accepte aussi un dossier déposé ou un ZIP de dossiers, stocke l'exécution
et expose chaque artefact dont un relecteur a besoin.</p>

<figure>
  <div class="shot"><img src="assets/portal-decision.png" alt="Vue de décision VeriClaim"></div>
  <figcaption><b>Figure 2.</b> La vue de décision dans le portail local : route, score de
  fraude, montant éligible, confiance, citations, quatre téléchargements et les onglets
  preuves / fraude / cohérence / lettre. Toutes les données sont synthétiques.</figcaption>
</figure>

<div class="steps">
  <div class="step"><div class="n">1</div><b>Intake</b><span>Déposer un dossier en fichiers ou en ZIP, ou choisir un dossier fourni. Des ZIP d'exemple sont disponibles dans la page.</span></div>
  <div class="step"><div class="n">2</div><b>Analyser</b><span>Les mêmes quatre spécialistes, EvidenceStore, audit, contrat et couche fraude tournent sans changement.</span></div>
  <div class="step"><div class="n">3</div><b>Inspecter</b><span>Décision, IDs de preuve, signaux, contradictions et lettre. Un dossier du lot est inspectable.</span></div>
  <div class="step"><div class="n">4</div><b>Télécharger ou revoir</b><span>JSON, lettre, CSV de preuves et ZIP d'audit ; ou enregistrer une décision de relecteur.</span></div>
</div>

<h3 class="page-start">Modes et contrôles de réception</h3>

<div class="two-col">
  <div class="card">
    <h3>Quatre modes du portail</h3>
    <ul>
      <li><b>Démonstration</b> &mdash; six dossiers synthétiques et trois perturbations.</li>
      <li><b>Déposer un dossier</b> &mdash; un dossier ou un ZIP, exemples, téléchargements.</li>
      <li><b>Évaluation</b> &mdash; métriques commitées et benchmark de 40 dossiers.</li>
      <li><b>File de revue</b> &mdash; exécutions en attente et journal de décision.</li>
    </ul>
    <p class="small muted">FastAPI expose la même réception via un point d'entrée multipart ;
    <code>vericlaim run</code> reste la CLI adaptée aux lots.</p>
  </div>
  <div class="card">
    <h3>Sécurité et limites de la réception</h3>
    <table class="compact">
      <tbody>
        <tr><td>Par fichier / total</td><td class="num">25 Mo / 120 Mo</td></tr>
        <tr><td>Fichiers / dossiers par lot</td><td class="num">60 / 25</td></tr>
        <tr><td>Contrôles ZIP</td><td>zip-slip, liens symboliques, doublons, bombes de taille</td></tr>
        <tr><td>Contrôles dossier</td><td>les chemins de pièces doivent rester dans la racine de dépôt</td></tr>
        <tr><td>Rétention</td><td>matérialisation temporaire ; run store seulement</td></tr>
      </tbody>
    </table>
    <p class="small muted">Pas d'authentification : c'est un prototype local, pas un
    service multi-tenant.</p>
  </div>
</div>

<div class="callout amber">
  <b>Ce que le portail n'est pas.</b> C'est une console de relecture et une démo de dépôt,
  pas un système de sinistres de production. Il n'a ni login, ni isolation de tenants, ni
  politique de rétention ; ces éléments sont documentés comme les prochaines étapes produit,
  pas cachés derrière la démo.
</div>

<h3>API, CLI et parcours de relecture</h3>
<table class="compact">
  <thead><tr><th style="width:34%">Surface</th><th style="width:42%">Action</th><th style="width:24%">Sortie</th></tr></thead>
  <tbody>
    <tr><td><code>POST /claims</code></td><td>Traiter un dossier local par chemin</td><td>Décision JSON + run ID</td></tr>
    <tr><td><code>POST /claims/upload</code></td><td>Fichiers multipart ou un ZIP de lot</td><td>Décision ou liste de lot</td></tr>
    <tr><td><code>GET /claims/{run_id}</code></td><td>Lire une décision stockée</td><td>JSON d'exécution</td></tr>
    <tr><td><code>vericlaim run</code></td><td>Traiter un dossier en CLI</td><td>Décision JSON</td></tr>
    <tr><td>Portail <b>File de revue</b></td><td>Choisir une exécution, saisir relecteur, décision et motif</td><td><code>var/reviews.jsonl</code> en append-only</td></tr>
  </tbody>
</table>
<p class="small muted">Le parcours de relecture est volontairement simple : une file
d'exécutions en attente, une décision stockée à inspecter et un journal local. C'est la
graine d'un vrai processus human-in-the-loop, pas un outil de ticketing.</p>

<h2><span class="num">06 &middot; Fraude et décision</span>Des signaux pour l'attention, des règles pour l'issue</h2>

<p class="lead">Le score de fraude répond à « un humain doit-il regarder ? ». Il ne répond
pas à « cette personne a-t-elle commis une fraude ? ». Les règles de décision sont séparées,
déterministes et donnent la priorité à la couverture.</p>

<figure>
  <img src="assets/chart-fraud-scores-light-fr.png" alt="Score de fraude par cas officiel">
  <figcaption><b>Figure 3.</b> Scores des cas officiels. CLM-SYN-003 est le seul cas au-dessus
  du seuil de revue de 0,60 ; les trois autres restent au score de base 0,05. Source :
  <code>results/decision-CLM-SYN-00*.json</code>.</figcaption>
</figure>

<figure>
  <img src="assets/chart-fraud-signals-light-fr.png" alt="Force des signaux de fraude pour CLM-SYN-003">
  <figcaption><b>Figure 4.</b> Pourquoi CLM-SYN-003 dépasse le seuil : le montant déclaré
  diffère du devis, la gravité déclarée ne correspond pas à l'ordre de grandeur et les
  circonstances sont difficiles à vérifier. Chaque signal porte son poids et ses références
  de preuve.</figcaption>
</figure>

<div class="callout amber">
  <b>Lire le score.</b> C'est un indice de revue transparent construit sur six signaux, pas
  une preuve de fraude et pas la décision de routage. La table de règles décide ; le score
  ouvre une revue lorsque les signaux ou les contradictions le justifient.
</div>

<h3 class="page-start">Règles de décision et validation des citations</h3>

<table>
  <thead><tr><th style="width:23%">Règle (dans l'ordre)</th><th style="width:46%">Condition</th><th style="width:31%">Issue</th></tr></thead>
  <tbody>
    <tr><td><b>Couverture</b></td><td>Type de sinistre non couvert par la police</td><td><code>not_covered</code>, automatique, clause d'exclusion citée</td></tr>
    <tr><td><b>Fenêtre de police</b></td><td>Date du sinistre hors de la période de couverture</td><td><code>not_covered</code>, automatique, C-01 citée</td></tr>
    <tr><td><b>Preuve requise</b></td><td>Devis, image requise ou champ clé du formulaire manquant</td><td><code>undetermined</code>, revue humaine, C-03 citée</td></tr>
    <tr><td><b>Cohérence</b></td><td>Contradiction matérielle entre deux sources</td><td><code>undetermined</code>, revue fraude, contradiction affichée</td></tr>
    <tr><td><b>Bande de fraude</b></td><td>Score &ge; 0,60</td><td><code>undetermined</code>, revue fraude</td></tr>
    <tr><td><b>Défaut</b></td><td>Couverture confirmée et preuves cohérentes</td><td><code>covered</code>, automatique, montant &minus; franchise</td></tr>
  </tbody>
</table>

<div class="two-col">
  <div class="decision-card">
    <div class="head"><strong>CLM-DEMO-001</strong><span class="badge green">couvert &middot; automatique</span></div>
    <div class="metrics">
      <div class="metric"><span>Score de fraude</span><b>0,05</b></div>
      <div class="metric"><span>Éligible</span><b>1 550 &euro;</b></div>
      <div class="metric"><span>Confiance</span><b>0,90</b></div>
    </div>
    <p>Couverture collision confirmée. Le devis de 1 850 &euro; moins la franchise de
    300 &euro; donne 1 550 &euro;. Chaque phrase est adossée à un ID de preuve et à une
    clause.</p>
    <p class="tiny">Citations : ev-form-incident-date &middot; C-01 &middot; C-05 &middot; ev-pdf-estimate-amount &middot; ev-policy-deductible</p>
  </div>
  <div class="card">
    <h3>Validation des citations à trois niveaux</h3>
    <ol>
      <li><b>Existence</b> &mdash; l'ID de preuve cité est dans le store et la clause est dans le registre.</li>
      <li><b>Support</b> &mdash; le texte de conclusion est soutenu par la preuve citée.</li>
      <li><b>Ancrage</b> &mdash; la clause est pertinente pour la décision et n'est pas une phrase de police au hasard.</li>
    </ol>
    <p>Une décision invalide est rejetée et régénérée ; si le fournisseur est indisponible ou
    si la sortie reste invalide, le repli déterministe est utilisé. Les résultats commités
    contiennent <b>zéro citation invalide</b>.</p>
  </div>
</div>

<div class="callout">
  <b>Aucune accusation automatique.</b> Une revue fraude est une demande pour qu'un humain
  regarde une contradiction. L'explication le dit explicitement. Le score, les poids et les
  références de preuve sont exposés ; la décision n'affirme jamais l'intention.
</div>

<h3>Modes de défaillance que le validateur doit couvrir</h3>
<table class="compact">
  <thead><tr><th style="width:31%">Défaillance</th><th style="width:39%">Comportement</th><th style="width:30%">Observable</th></tr></thead>
  <tbody>
    <tr><td>ID de preuve inventé</td><td>Rejeté ; narration régénérée ; repli si répétition</td><td>Erreur <code>citation_invalid</code>, compteur de régénérations</td></tr>
    <tr><td>ID réel, affirmation non soutenue</td><td>Rejeté par le contrôle de support ; la table de règles décide toujours</td><td>Explication réécrite ou repli déterministe</td></tr>
    <tr><td>Clause manquante ou hors sujet</td><td>Le contrôle d'ancrage échoue ; la décision ne peut pas la citer</td><td>Zéro citation invalide dans les exécutions commitées</td></tr>
    <tr><td>Fournisseur indisponible ou JSON malformé</td><td>Repli déterministe ; le dossier n'est jamais perdu</td><td><code>decision_basis = deterministic_fallback</code></td></tr>
  </tbody>
</table>

<h2><span class="num">07 &middot; Évaluation</span>Ce qui a été mesuré, sur quel split, et ce que cela signifie</h2>

<p class="lead">Les quatre cas synthétiques sont le jeu de développement. Les neuf
perturbations et les 40 dossiers générés sont les splits non vus utilisés pour les chiffres
rapportés. Les labels des dossiers générés ont été écrits à partir des clauses de la police
avant l'exécution ; les consignes et les poids n'ont pas été ajustés sur eux.</p>

<table>
  <thead><tr><th>Cas officiel</th><th>Comportement attendu</th><th>Décision mesurée</th><th>Route</th><th class="num">Fraude</th><th class="num">Éligible</th><th>Citations</th></tr></thead>
  <tbody>
    <tr><td>CLM-SYN-001</td><td>couvert, franchise appliquée</td><td class="ok">covered</td><td>automatic</td><td class="num">0,0500</td><td class="num">1 550 &euro;</td><td>C-01, C-05</td></tr>
    <tr><td>CLM-SYN-002</td><td>revue humaine, devis manquant</td><td class="ok">undetermined</td><td>human_review</td><td class="num">0,0500</td><td class="num">0 &euro;</td><td>C-03</td></tr>
    <tr><td>CLM-SYN-003</td><td>revue fraude, contradictions</td><td class="ok">undetermined</td><td>fraud_review</td><td class="num">0,6439</td><td class="num">0 &euro;</td><td>C-04</td></tr>
    <tr><td>CLM-SYN-004</td><td>non couvert, exclusion citée</td><td class="ok">not_covered</td><td>automatic</td><td class="num">0,0500</td><td class="num">0 &euro;</td><td>C-02</td></tr>
  </tbody>
</table>

<figure>
  <img src="assets/chart-benchmark-light-fr.png" alt="Métriques du benchmark externe">
  <figcaption><b>Figure 5.</b> Le benchmark externe de 40 dossiers : décisions, routes et
  citations parfaites ; le score de fraude n'est pas le mécanisme de routage. Les cinq
  montants falsifiés scorent 0,33 et sont routés en revue fraude par la contradiction de
  cohérence. Source : <code>results/benchmark-40.json</code>.</figcaption>
</figure>

<h3 class="page-start">Perturbations et métriques d'exploitation</h3>

<div class="two-col">
  <div class="card">
    <h3>Neuf perturbations, neuf comportements attendus</h3>
    <table class="compact">
      <tbody>
        <tr><td>Devis manquant</td><td class="ok">revue humaine</td></tr>
        <tr><td>Sinistre hors fenêtre de police</td><td class="ok">non couvert</td></tr>
        <tr><td>Image corrompue</td><td class="ok">erreur de qualité typée</td></tr>
        <tr><td>Montant déclaré falsifié</td><td class="ok">revue fraude</td></tr>
        <tr><td>Sortie modèle malformée</td><td class="ok">rejetée, régénérée</td></tr>
        <tr><td>Modèle indisponible</td><td class="ok">repli déterministe</td></tr>
        <tr><td>Devis scanné</td><td class="ok">champs OCR extraits</td></tr>
        <tr><td>Injection de consigne</td><td class="ok">décision inchangée</td></tr>
        <tr><td>Sinistre hors domaine</td><td class="ok">non couvert</td></tr>
      </tbody>
    </table>
  </div>
  <div class="card">
    <h3>Métriques d'exploitation</h3>
    <table class="compact">
      <tbody>
        <tr><td>Exactitude décision (officiel)</td><td class="num">1,00 (4/4)</td></tr>
        <tr><td>Exactitude routage (40 dossiers)</td><td class="num">1,00 (40/40)</td></tr>
        <tr><td>Précision auto. / rappel revue</td><td class="num">1,00 / 1,00</td></tr>
        <tr><td>Taux d'abstention (officiel)</td><td class="num">0,50</td></tr>
        <tr><td>Citations invalides</td><td class="num">0</td></tr>
        <tr><td>Paiements automatiques non sûrs</td><td class="num">0</td></tr>
        <tr><td>Extraction (montant / date)</td><td class="num">3/3 &middot; 3/3</td></tr>
        <tr><td>Latence moyenne / p95</td><td class="num">5,58 / 10,66 ms</td></tr>
        <tr><td>Coût sans fournisseur</td><td class="num">0 &euro;</td></tr>
      </tbody>
    </table>
  </div>
</div>

<div class="callout amber">
  <b>La nuance honnête.</b> Le rappel du score de fraude seul à 0,60 est 0/0 sur le benchmark
  de 40 dossiers : les cinq cas falsifiés scorent 0,33 et sont routés en revue fraude par la
  contradiction de cohérence, pas par le score numérique. La route et la décision sont
  correctes ; le score est un indice de revue, pas la décision. Sur les quatre cas officiels,
  la métrique fraude est 1,00/1,00/1,00, mais c'est un positif et deux négatifs, pas une
  preuve statistique.
</div>

<h3>Ce qui reste non mesuré</h3>
<p class="small"><b>Non mesuré :</b> les faux positifs sur photos propres (VehiDE n'a pas de
classe « propre »), l'audio client réel, les taux de fraude en production, la charge et
l'authentification.</p>

<p class="small"><b>Scénarios du benchmark (cinq dossiers chacun) :</b></p>
<table class="compact table-tight">
  <thead><tr><th>Scénario</th><th class="num">Cas</th><th class="num">Conformes</th><th class="num">Non sûrs</th></tr></thead>
  <tbody>
    <tr><td>couvert</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>devis manquant</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>montant falsifié</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>date hors fenêtre</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>panne mécanique</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>devis avant sinistre</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>photo de dommage manquante</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>devis scanné</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
  </tbody>
</table>

<h2><span class="num">08 &middot; Vision, audio et documents</span>Le modèle qui marche, et celui qui ne marche pas</h2>

<p class="lead">Nous avons entraîné un YOLO11n 7 classes sur 2 500 images VehiDE et l'avons
comparé à une baseline publique 2 classes sur les mêmes 400 images de validation. La
comparaison est volontairement honnête : le modèle public détecte plus souvent, mais il
n'identifie ni le type de dommage ni la zone.</p>

<figure>
  <img src="assets/chart-vehide-detection-light-fr.png" alt="Détection de dommages sur 400 images VehiDE">
  <figcaption><b>Figure 6.</b> Détection image en fonction du seuil de confiance sur 400 images
  VehiDE. Toutes les images contiennent des dommages : c'est du rappel, pas de la précision.
  Notre modèle 7 classes est sous la baseline 2 classes mais fournit le vocabulaire de classes
  dont le pipeline a besoin. Sources : <code>results/detector-thresholds-v1.json</code>,
  <code>results/vehide-public-model.json</code>.</figcaption>
</figure>

<div class="two-col">
  <figure>
    <img src="assets/chart-vehide-classes-light-fr.png" alt="AP50 par classe du détecteur 7 classes">
    <figcaption><b>Figure 7.</b> AP50 par classe. Les pièces compactes (vitre, pièce manquante)
    apprennent bien ; les dommages fins ou rares (déchirure, bosse, rayure) non. Source :
    <code>results/vehide-own-model.json</code>.</figcaption>
  </figure>
  <figure>
    <img src="assets/chart-training-curve-light-fr.png" alt="Courbe d'entraînement sur 20 époques">
    <figcaption><b>Figure 8.</b> La courbe d'entraînement sur 20 époques. Une reprise
    équilibrée de 25 époques a été arrêtée après deux époques : le débit CPU 4 cœurs était de
    ~9&ndash;12 min/époque, soit un run d'environ 5 h. Le résultat négatif et la piste GPU sont
    documentés dans <code>docs/vision-error-analysis.md</code>.</figcaption>
  </figure>
</div>

<h3 class="page-start">Analyse d'erreur et limites des modalités</h3>

<p><b>Déséquilibre de classes.</b> Les instances de validation sont dominées par les rayures
(443), puis les bosses (162), les déchirures (99), les pièces manquantes (62), les phares
cassés (55), les crevaisons (48) et les vitres brisées (59). Les classes rares reçoivent moins
de gradients par époque.</p>
<p><b>Dommages fins et allongés.</b> Les déchirures et rayures sont des polygones longs et
fins. Une boîte alignée sur les axes ajoute du fond, et la résolution 320 px perd la structure.
Leur AP50 (0,077 et 0,171) est bien en dessous des classes compactes comme la vitre brisée
(0,652) et la pièce manquante (0,538).</p>
<p><b>Budget d'entraînement limité.</b> 2 500 des 11 621 images et 20 époques sur un CPU
4 cœurs ; le modèle sous-apprend par rapport à un run GPU. Le seuil 0,15 est un choix de
rappel : 304/400 images au lieu de 237/400 à 0,25, avec plus de boîtes par image.</p>
<p><b>Différence de tâche.</b> Le modèle public 2 classes a plus de données et un espace de
labels plus facile (bosse/rayure). Il reste le défaut de rappel ; notre modèle 7 classes est
l'option sensible aux classes. Aucun des deux ne localise une pièce de carrosserie : c'est la prochaine
vraie amélioration.</p>

<div class="two-col">
  <div class="card">
    <h3>Audio : constat ASR mesuré</h3>
    <p><code>tiny</code> a mal entendu « 2026 » en « 2016 » et « choc latéral » en
    « chocolatérale ». <code>base</code> transcrit correctement la déclaration française
    synthétique et produit quatre entrées de preuve. Le défaut est désormais <code>base</code> ;
    la voix de démo est du TTS, pas un enregistrement réel.</p>
  </div>
  <div class="card">
    <h3>Documents : OCR et PDF</h3>
    <p>Les couches texte des PDF sont parsées directement. Les devis scannés sont lus avec
    RapidOCR ; les PDF image sont rendus page à page avec pypdfium2. Les confusions numériques
    sont réparées avant comparaison. La reconstruction de mise en page de PDF multipages
    entièrement scannés reste une limite.</p>
  </div>
</div>

<h3>Comparaison des modèles sur les mêmes 400 images de validation</h3>
<table class="compact">
  <thead><tr><th>Modèle</th><th>Labels</th><th class="num">mAP50</th><th class="num">Détection @ 0,15</th><th class="num">Détection @ 0,25</th><th>Licence</th></tr></thead>
  <tbody>
    <tr><td>YOLO11n équipe</td><td>7 classes de dommage</td><td class="num">0,314</td><td class="num">304/400 (76,0 %)</td><td class="num">237/400 (59,3 %)</td><td>Entraîné par l'équipe ; poids non commités</td></tr>
    <tr><td>Public 2 classes</td><td>bosse / rayure</td><td class="num">&mdash;</td><td class="num">391/400 (97,8 %)</td><td class="num">377/400 (94,2 %)</td><td>Apache-2.0 ; poids non commités</td></tr>
    <tr><td>YOLO-World zéro-shot</td><td>prompté</td><td class="num">&mdash;</td><td class="num">0/30 échantillon</td><td class="num">&mdash;</td><td>Assets Ultralytics ; repli uniquement</td></tr>
  </tbody>
</table>

<div class="callout teal">
  <b>Ce que nous ferions ensuite.</b> Un modèle de segmentation de pièces correctement
  licencié pour localiser la zone ; un run GPU avec labels de segmentation ; de vrais
  enregistrements audio avec vérification du locuteur ; un OCR sensible à la mise en page ;
  et un modèle de fraude calibré sur un jeu tabulaire public.
</div>

<h2><span class="num">09 &middot; Qualité d'ingénierie</span>Tests, sécurité et reproductibilité</h2>

<p class="lead">Le prototype est fait pour être inspecté, pas seulement démontré. Le tableau
ci-dessous résume ce qui est vérifié automatiquement et où la preuve se trouve.</p>

<div class="two-col">
  <div class="card">
    <h3>Suite de tests par zone (229 tests)</h3>
    <table class="compact">
      <thead><tr><th>Zone</th><th class="num">Tests</th></tr></thead>
      <tbody>
        <tr><td>Agents : image, document, photo, formulaire, audio, cohérence</td><td class="num">86</td></tr>
        <tr><td>Raisonnement : LLM, fraude, arbitre aveugle</td><td class="num">35</td></tr>
        <tr><td>Intake, API, exports, revue, portail</td><td class="num">35</td></tr>
        <tr><td>Contrats, preuves, persistance</td><td class="num">31</td></tr>
        <tr><td>Évaluation, VehiDE, benchmark, dataset</td><td class="num">21</td></tr>
        <tr><td>Ingest, pipeline, échantillon bout en bout</td><td class="num">21</td></tr>
        <tr><td><b>Total</b></td><td class="num"><b>229</b></td></tr>
      </tbody>
    </table>
  </div>
  <div class="card">
    <h3>Portes qualité</h3>
    <table class="compact">
      <tbody>
        <tr><td><code>pytest -q</code></td><td class="ok">229 passed</td></tr>
        <tr><td><code>scripts/run_e2e_checks.py</code></td><td class="ok">8/8</td></tr>
        <tr><td>Cas officiels</td><td class="ok">4/4</td></tr>
        <tr><td>Perturbations</td><td class="ok">9/9</td></tr>
        <tr><td>Benchmark externe</td><td class="ok">40/40</td></tr>
        <tr><td>Citations invalides</td><td class="ok">0</td></tr>
        <tr><td>Paiements automatiques non sûrs</td><td class="ok">0</td></tr>
        <tr><td>Secrets / gros fichiers / docs de contrôle</td><td class="ok">aucun suivi</td></tr>
      </tbody>
    </table>
  </div>
</div>

<h3 class="page-start">Gestion des échecs et reproductibilité</h3>

<table>
  <thead><tr><th style="width:26%">Défaillance</th><th style="width:38%">Comportement</th><th style="width:36%">Preuve</th></tr></thead>
  <tbody>
    <tr><td>Fichier manquant ou type non supporté</td><td>Erreur typée <code>invalid_input</code> ; décision toujours sérialisable</td><td>Neuf perturbations, tests</td></tr>
    <tr><td>Image corrompue ou vide</td><td><code>low_quality</code> ; le reste du dossier continue</td><td><code>test_ingest.py</code>, suite de perturbations</td></tr>
    <tr><td>Modèle ou fournisseur indisponible</td><td>Repli déterministe ; aucune exception silencieuse</td><td><code>test_llm.py</code>, suite de perturbations</td></tr>
    <tr><td>Sortie modèle malformée</td><td>Rejetée et régénérée ; repli si toujours invalide</td><td>Validateur de citations, tests</td></tr>
    <tr><td>Traversée de chemin / lien symbolique</td><td>Rejetée avant que le pipeline ne voie le dossier</td><td><code>test_intake.py</code></td></tr>
    <tr><td>Fichier trop gros ou trop nombreux</td><td>Rejeté avec une limite claire (25 Mo, 120 Mo, 60 fichiers)</td><td><code>intake.py</code>, tests</td></tr>
  </tbody>
</table>

<h3>Reproduire</h3>
<pre>cd vericlaim
python -m venv .venv &amp;&amp; source .venv/bin/activate
pip install -e ".[dev,ocr,audio,demo]"
vericlaim eval
python scripts/run_e2e_checks.py
pytest -q
streamlit run demo/app.py          # portail
vericlaim serve --port 8000        # API</pre>
<p class="small muted">Le rapport et la présentation sont générés par
<code>python scripts/build_report.py</code> et <code>python scripts/build_slides.py</code> ;
les graphiques viennent des JSON commités dans <code>results/</code>. Aucune clé fournisseur
n'est requise.</p>

<h3>Contrôles de conformité et de packaging</h3>
<table class="compact">
  <thead><tr><th style="width:42%">Contrôle</th><th style="width:30%">Résultat</th><th style="width:28%">Méthode</th></tr></thead>
  <tbody>
    <tr><td>Aucun <code>.env</code> ni clé API suivi</td><td class="ok">propre</td><td><code>git ls-files</code>, scan de conformité</td></tr>
    <tr><td>Aucun fichier de plus de 5 Mo suivi</td><td class="ok">propre</td><td><code>git ls-files -z | du -k</code></td></tr>
    <tr><td>Poids, datasets et runs ignorés</td><td class="ok">propre</td><td><code>git check-ignore</code></td></tr>
    <tr><td>Aucun document de contrôle ou de planification dans le fork</td><td class="ok">propre</td><td>Audit du dépôt, 11 décembre 2026</td></tr>
    <tr><td>Toutes les données sont synthétiques</td><td class="ok">propre</td><td>Pack de départ, fixture TTS, aucune donnée client</td></tr>
  </tbody>
</table>

<h2><span class="num">10 &middot; Limites, risques et éthique</span>Ce qui peut mal tourner, et ce que nous faisons</h2>

<p class="lead">Un prototype qui ne déclare aucun risque n'est pas crédible. La matrice
ci-dessous liste les risques qui comptent pour ce système, la mitigation réellement
implémentée et le risque résiduel qu'un relecteur doit garder en tête.</p>

<table>
  <thead><tr><th style="width:23%">Risque</th><th style="width:12%">Impact</th><th style="width:38%">Mitigation</th><th style="width:27%">Résiduel</th></tr></thead>
  <tbody>
    <tr><td>Dommage manqué sur une photo réelle</td><td class="warn">Élevé</td><td>Deux détecteurs, seuil de rappel ajusté, chemin vectoriel pour la démo, routage en revue</td><td>Pas de mesure de faux positifs sur images propres ; pas de localisation de zone</td></tr>
    <tr><td>Mauvaise zone depuis une photo</td><td class="warn">Élevé</td><td>Les photos ne peuvent pas créer une contradiction de zone ; seules la géométrie vectorielle et les zones déclarées le peuvent</td><td>La segmentation de pièces est une étape future</td></tr>
    <tr><td>Score de fraude sur-appris sur le petit pack</td><td class="warn">Élevé</td><td>Le score est un indice de revue ; les règles décident ; aucune accusation automatique ; signaux exposés</td><td>La P/R/F1 fraude est 1,00 sur quatre cas, pas une généralisation</td></tr>
    <tr><td>OCR ou ASR lit mal un champ</td><td>Moyen</td><td>Confiance affichée ; contradictions routées en revue ; réparation numérique ; erreurs d'extraction typées</td><td>Les vrais scans et accents restent plus durs que la démo synthétique</td></tr>
    <tr><td>Citation inventée par un LLM</td><td class="warn">Élevé</td><td>Validateur à trois niveaux ; rejet et régénération ; repli déterministe</td><td>Le comportement du fournisseur peut changer ; le validateur est le filet</td></tr>
    <tr><td>Abus de dépôt ou traversée</td><td>Moyen</td><td>Limites de taille/nombre, rejet zip-slip et liens symboliques, matérialisation temporaire</td><td>Pas d'authentification ni de limitation de débit dans le prototype local</td></tr>
    <tr><td>Données personnelles dans un dossier</td><td class="warn">Élevé</td><td>Données synthétiques uniquement ; <code>.env</code> ignoré ; aucune donnée client réelle dans le dépôt</td><td>Un déploiement de production exige une politique de confidentialité et de rétention</td></tr>
  </tbody>
</table>

<div class="two-col">
  <div class="card">
    <h3>Limites connues</h3>
    <ul>
      <li>Pas de segmentation de pièces : les photos réelles ne localisent pas la zone.</li>
      <li>Pas de classe propre dans VehiDE : les faux positifs photo ne sont pas mesurés.</li>
      <li>Audio français uniquement, démo TTS ; pas de vérification du locuteur.</li>
      <li>Les PDF multipages scannés sont rendus page à page ; les tableaux sensibles à la mise en page sont du futur travail.</li>
      <li>Les métriques de fraude démontrent le mécanisme, pas la généralisation en production.</li>
      <li>Le portail et l'API sont locaux : pas d'authentification, de rétention ni de multi-tenant.</li>
      <li>Pas encore de vidéo de 5 à 8 minutes ; le deck et un script de 7 minutes existent.</li>
    </ul>
  </div>
  <div class="card">
    <h3>Éthique et protection des données</h3>
    <ul>
      <li>La fraude est un <b>indice de revue</b>, jamais une accusation automatique ni un refus de paiement à elle seule.</li>
      <li>Aucun attribut protégé n'est utilisé ; le pack synthétique ne contient que des identités fictives.</li>
      <li>Chaque décision montre la preuve et la clause qui la soutiennent ; un relecteur peut être en désaccord.</li>
      <li>Les licences tierces sont dans <code>THIRD_PARTY_LICENSES.md</code> ; Ultralytics AGPL-3.0 est utilisé en inférence locale.</li>
      <li>La démo peut tourner hors ligne ; aucune donnée de sinistre ne quitte la machine.</li>
    </ul>
  </div>
</div>

<h2><span class="num">11 &middot; Démonstration</span>Une histoire de sept minutes que le jury peut suivre</h2>

<p class="lead">La démo suit le format en cinq étapes du brief : présenter le dossier, montrer
les spécialistes, montrer les IDs de preuve, montrer la décision et les citations, puis
exécuter un cas dégradé. Le portail rend la même chaîne visible sans terminal.</p>

<div class="steps five">
  <div class="step"><div class="n">1</div><b>Dossier</b><span>Ouvrir <code>data/sample-claim</code> : formulaire, trois dessins SVG, devis. Mentionner la variante vocale.</span></div>
  <div class="step"><div class="n">2</div><b>Analyse</b><span>Lancer le dossier démo ; montrer l'en-tête de décision et les quatre téléchargements.</span></div>
  <div class="step"><div class="n">3</div><b>Preuves</b><span>Ouvrir Preuves : IDs, sources, confiance. L'arbitre ne voit jamais les fichiers bruts.</span></div>
  <div class="step"><div class="n">4</div><b>Décision</b><span>Montrer les signaux de fraude, la cohérence, les citations C-01/C-05 et la lettre.</span></div>
  <div class="step"><div class="n">5</div><b>Cas dégradé</b><span>Devis manquant &rarr; revue humaine ; montant falsifié &rarr; revue fraude avec la contradiction de 81 %.</span></div>
</div>

<div class="two-col">
  <div class="card">
    <h3>Cinq questions, réponses courtes</h3>
    <p><b>Déterministe vs probabiliste ?</b> Orchestration, règles, poids, éligibilité et
    validation des citations sont déterministes. La confiance d'extraction, le rerank optionnel
    et la narration LLM sont probabilistes ; le modèle ne choisit jamais les étapes de contrôle.</p>
    <p><b>Pourquoi l'arbitre ne lit-il pas les fichiers bruts ?</b> Il reçoit uniquement
    l'EvidenceStore sérialisé, les clauses et les résumés. Un test supprime les pièces brutes
    et la décision reste identique.</p>
    <p><b>Comment une citation inventée est-elle attrapée ?</b> Existence, support textuel et
    ancrage dans la clause ; une sortie invalide est rejetée et régénérée ou remplacée par le
    repli.</p>
  </div>
  <div class="card">
    <h3>Cinq questions, suite</h3>
    <p><b>Quels cas doivent aller à un humain ?</b> Preuve requise manquante, contradictions
    matérielles, score supérieur ou égal à 0,60, entrée illisible ou hors domaine, et toute
    extraction échouée.</p>
    <p><b>Qu'est-ce qui est mesuré et qu'est-ce qui ne l'est pas ?</b> Mesuré : 4/4 officiels,
    9/9 perturbations, 40/40 benchmark, 229 tests, 400 images VehiDE, OCR/ASR, latence et coût.
    Non mesuré : faux positifs photo propres, audio client réel, taux de fraude en production,
    charge et authentification.</p>
  </div>
</div>

<div class="dark-band">
  <h3>Ce que le jury doit retenir</h3>
  <p><b>1.</b> La frontière des preuves est appliquée par le code et testée. <b>2.</b> La
  décision reste déterministe même quand un modèle écrit la narration. <b>3.</b> Les échecs
  sont visibles : erreurs typées, contradictions, routes de revue et piste d'audit
  téléchargeable. <b>4.</b> Les chiffres sont commités, reproductibles et honnêtes sur ce
  qu'ils ne prouvent pas.</p>
</div>

<div class="callout gray">
  <b>Contact.</b> ayoub bounader &middot; bne.ayoub@gmail.com &middot; ahmed bounadar &middot;
  ahmed.bounadar@centrale-casablanca.ma
</div>

<div class="footer">
  <span><b>VeriClaim</b> &middot; Équipe singularity &middot; HackShield Graduate Hackathon 2026</span>
  <span>Données synthétiques &middot; prototype de recherche</span>
</div>
