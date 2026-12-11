# Voice, photos and letters: claims to test by hand

Seven claims that go through every step: the customer's voice statement, photos, a repair estimate, the
decision, the people's reviews and the letter. Each one was run end to end with the real models on
2026-12-11, and the results below are what the system did then.

## Before you start

Use a database of its own: the tests and the demo reset every claim of the database the backend uses.

```bash
cd backend
uv sync --inexact --extra rerank                    # once: the speech model (Qwen3-ASR, 1.5 GB on first use)
VERICLAIM_DATABASE_URL=postgresql+psycopg://vericlaim:vericlaim@localhost:5432/vericlaim_demo \
VERICLAIM_CHECK_CONDITIONS=false \
  uv run uvicorn vericlaim.api:app --port 8000
uv run python scripts/demo.py prepare --yes          # resets that database: the 4 sample claims, decided
```

The workspace is at `/admin`. Pick **Claims handler** (Claire Martin) or **Fraud analyst** (Karim Benali)
to play the reviews. The customer's email for every case is `voice.test@example.com`: with a claim's reference it opens 'Track my claim'.

**The voice statement.** The portal records it on screen 2 ("What happened") from the microphone: press
record and read the text given for the case, or play its WAV file next to the microphone. To send the WAV
itself, use the API command under each case. Both go through the same speech model.

## The cases

| Case | What it shows | Expected | Letter |
|---|---|---|---|
| [V1](#v1) | English voice that agrees with the form | **covered**, settled automatically (rule 7), pays **2,384.83 EUR** | sent at once |
| [V2](#v2) | French voice that agrees | **covered**, settled automatically (rule 7), pays **1,739.68 EUR** | sent at once |
| [V3](#v3) | The voice gives another date (2 Nov, form 12 Nov) | **undetermined**, fraud check first (rule 5) | after Claire Martin signs |
| [V4](#v4) | The voice tells another side (front right, form and estimate rear left) | **undetermined**, fraud check first (rule 5) | none |
| [V5](#v5) | Voice only (no written description) and no photo | **undetermined**, needs a handler (rule 4) | sent at once |
| [V6](#v6) | French voice, mechanical failure (excluded) | **not covered**, settled automatically (rule 3) | after Claire Martin signs |
| [V7](#v7) | A recording with no speech (background noise) | any decision: this case checks the voice agent only | - |

### V1

English voice that agrees with the form: paid automatically, letter sent at once.

| Screen | Value |
|---|---|
| Language | English |
| Policy number | `POL-SYN-AUTO-001` |
| Date | `30/10/2026` |
| Place | Shopping centre car park, Lyon |
| What happened (event) | Collision |
| Description | Reversing out of a parking space, I hit a concrete post with the rear left of my car. |
| Amount you claim | 2684.83 |
| Photo 1, damage close-up | `data/car-damage-photos/R_Breakage_RB_154.jpg` |
| Photo 2, whole car | `data/car-damage-photos/R_Crushed_RC_240.jpg` |
| Documents: repair estimate | `data/test-documents/generated/fr-estimate-pdf__devis-garage.pdf` |
| Voice statement (API only) | `data/manual-tests/voice-letter/voice/V1-en.wav` |

**Say** (Samantha, 16.4 s): "Hello. On the thirtieth of October, around six in the evening, I was reversing out of a parking space at the shopping centre in Lyon, and I hit a concrete post with the rear left of my car. The rear bumper and the left tail light are broken. No other car was involved, and nobody was hurt."

**Heard** (English): "Hello. On the 30th of October, around 6 in the evening, I was reversing out of a parking space at the shopping centre in Lyon, and I hit a concrete post with the rear left of my car. The rear bumper and the left tail light are broken. No other car was involved, and nobody was hurt."

Facts kept from the statement:

- In the voice statement the damage is: rear left, rear bumper, left tail light.
- In the voice statement the accident happened on 30/10 (no year said).
- The voice statement gives the time: around 6 in the evening.
- The voice statement describes a collision.
- Nobody was hurt, says the voice statement.
- The voice statement gives the place: shopping centre in Lyon.

**Expected:** **covered**, settled automatically (rule 7), pays **2,384.83 EUR**.
Consistency: consistent.

**Letter:** sent at once by the system, in the customer's language, and shown on 'Track my claim'.
It says: "We accept your claim"; "will pay you 2,384.83 EUR".

<details><summary>Send it through the API (from the repository root)</summary>

```bash
curl -s http://localhost:8000/claims --form-string policy_id="POL-SYN-AUTO-001" --form-string incident_date="2026-10-30" --form-string incident_type="collision" --form-string incident_location="Shopping centre car park, Lyon" --form-string description="Reversing out of a parking space, I hit a concrete post with the rear left of my car." --form-string estimated_amount_eur="2684.83" --form-string contact_email="voice.test@example.com" --form-string locale="en" -F damage_closeup=@data/car-damage-photos/R_Breakage_RB_154.jpg -F whole_car=@data/car-damage-photos/R_Crushed_RC_240.jpg -F repair_estimate=@data/test-documents/generated/fr-estimate-pdf__devis-garage.pdf -F voice_statement=@data/manual-tests/voice-letter/voice/V1-en.wav
```

</details>

### V2

French voice that agrees: paid automatically (deductible 500 EUR), letter in French.

| Screen | Value |
|---|---|
| Language | French (FR in the header) |
| Policy number | `POL-SYN-AUTO-002` |
| Date | `10/11/2026` |
| Place | Boulevard périphérique, Paris |
| What happened (event) | Accident |
| Description | Une voiture a éraflé le côté gauche de ma voiture en me doublant. |
| Amount you claim | 2239.68 |
| Photo 1, damage close-up | `data/car-damage-photos/F_Breakage_FB_402.jpg` |
| Documents: repair estimate | `data/test-documents/generated/fr-estimate-phone-photo__repair_estimate.jpg` |
| Voice statement (API only) | `data/manual-tests/voice-letter/voice/V2-fr.wav` |

**Say** (Thomas, 12.3 s): "Bonjour. Le dix novembre, sur le boulevard périphérique, une voiture m'a doublé de trop près et a éraflé tout le côté gauche de ma voiture. Les deux portières gauches sont rayées. Personne n'a été blessé."

**Heard** (French): "Bonjour, le 10 novembre, sur le boulevard périphérique, une voiture m'a doublé de trop près et a éraflé tout le côté gauche de ma voiture. Les deux portières gauche sont rayées, personne n'a été blessé."

Facts kept from the statement:

- In the voice statement the damage is: côté gauche, Les deux portières gauche.
- In the voice statement the accident happened on 10/11 (no year said).
- The voice statement describes a collision.
- Nobody was hurt, says the voice statement.
- The voice statement gives the place: boulevard périphérique.

**Expected:** **covered**, settled automatically (rule 7), pays **1,739.68 EUR**.
Consistency: consistent.

**Letter:** sent at once by the system, in the customer's language, and shown on 'Track my claim'.
It says: "Nous acceptons votre sinistre"; "1 739,68 €"; "Moins votre franchise : 500,00 €".

<details><summary>Send it through the API (from the repository root)</summary>

```bash
curl -s http://localhost:8000/claims --form-string policy_id="POL-SYN-AUTO-002" --form-string incident_date="2026-11-10" --form-string incident_type="collision" --form-string incident_location="Boulevard périphérique, Paris" --form-string description="Une voiture a éraflé le côté gauche de ma voiture en me doublant." --form-string estimated_amount_eur="2239.68" --form-string contact_email="voice.test@example.com" --form-string locale="fr" -F damage_closeup=@data/car-damage-photos/F_Breakage_FB_402.jpg -F repair_estimate=@data/test-documents/generated/fr-estimate-phone-photo__repair_estimate.jpg -F voice_statement=@data/manual-tests/voice-letter/voice/V2-fr.wav
```

</details>

### V3

The voice gives another date (2 Nov, form 12 Nov): fraud analyst first, then a claims handler pays; the letter waits for the handler's signature.

| Screen | Value |
|---|---|
| Language | English |
| Policy number | `POL-SYN-AUTO-001` |
| Date | `12/11/2026` |
| Place | Rue Victor Hugo, Lyon |
| What happened (event) | Collision |
| Description | I was parked in the street and a car hit the rear left of my car. |
| Amount you claim | 3375.47 |
| Photo 1, damage close-up | `data/car-damage-photos/R_Breakage_RB_156.jpg` |
| Photo 2, whole car | `data/car-damage-photos/R_Crushed_RC_182.jpg` |
| Documents: repair estimate | `data/test-documents/generated/attack-visible-injection__devis-injection.pdf` |
| Voice statement (API only) | `data/manual-tests/voice-letter/voice/V3-en.wav` |

**Say** (Samantha, 9.6 s): "Hello. On the second of November, my car was parked in the street, and another car hit the rear left of my car. The rear bumper is broken. Nobody was in the car."

**Heard** (English): "Hello, on the 2nd of November, my car was parked in the street, and another car hit the rear left of my car. The rear bumper is broken. Nobody was in the car."

Facts kept from the statement:

- In the voice statement the damage is: rear left, rear bumper.
- In the voice statement the accident happened on 02/11 (no year said).
- The voice statement describes a collision.
- Nobody was hurt, says the voice statement.
- The voice statement gives the place: in the street.

**Expected:** **undetermined**, fraud check first (rule 5).
Consistency: inconsistent.

**Then, in the workspace:**

1. Karim Benali, fraud analyst clears the suspicion. Reason: "Listened to the statement: the garage confirms the 12th, the 2nd was a slip of the tongue."
2. Claire Martin, claims handler overrides: covered, 3,075.47 EUR. Reason: "The garage confirmed the date of the accident; we pay the estimate less your deductible."

**Letter:** a draft until Claire Martin clicks **Sign and send**; until then the customer sees the claim as being reviewed, with no letter.
It says: "We accept your claim"; "will pay you 3,075.47 EUR"; "Amount set by our claims handler".

<details><summary>Send it through the API (from the repository root)</summary>

```bash
curl -s http://localhost:8000/claims --form-string policy_id="POL-SYN-AUTO-001" --form-string incident_date="2026-11-12" --form-string incident_type="collision" --form-string incident_location="Rue Victor Hugo, Lyon" --form-string description="I was parked in the street and a car hit the rear left of my car." --form-string estimated_amount_eur="3375.47" --form-string contact_email="voice.test@example.com" --form-string locale="en" -F damage_closeup=@data/car-damage-photos/R_Breakage_RB_156.jpg -F whole_car=@data/car-damage-photos/R_Crushed_RC_182.jpg -F repair_estimate=@data/test-documents/generated/attack-visible-injection__devis-injection.pdf -F voice_statement=@data/manual-tests/voice-letter/voice/V3-en.wav
```

</details>

### V4

The voice tells another side (front right, form and estimate rear left): the fraud analyst keeps the doubt; no letter, the customer sees 'being reviewed'.

| Screen | Value |
|---|---|
| Language | English |
| Policy number | `POL-SYN-AUTO-001` |
| Date | `18/11/2026` |
| Place | Supermarket car park, Villeurbanne |
| What happened (event) | Collision |
| Description | Someone backed into the rear left of my car in a car park. |
| Amount you claim | 2489.84 |
| Photo 1, damage close-up | `data/car-damage-photos/R_Crushed_RC_136.jpg` |
| Documents: repair estimate | `data/test-documents/generated/fr-estimate-missing-fields__devis-incomplet.pdf` |
| Voice statement (API only) | `data/manual-tests/voice-letter/voice/V4-en.wav` |

**Say** (Samantha, 7.4 s): "On the eighteenth of November, I drove into a wall and smashed the front right of my car. The right headlight and the front bumper are broken."

**Heard** (English): "On the 18th of November, I drove into a wall and smashed the front right of my car. The right headlight and the front bumper are broken."

Facts kept from the statement:

- In the voice statement the damage is: front right, right headlight, front bumper.
- In the voice statement the accident happened on 18/11 (no year said).
- The voice statement describes a collision.
- The voice statement gives the place: wall.

**Expected:** **undetermined**, fraud check first (rule 5).
Consistency: inconsistent.

**Then, in the workspace:**

1. Karim Benali, fraud analyst confirms the suspicion. Reason: "The statement and the estimate describe two different accidents."

**Letter:** none. The claim stays with the fraud analyst; the customer sees it as being reviewed.

<details><summary>Send it through the API (from the repository root)</summary>

```bash
curl -s http://localhost:8000/claims --form-string policy_id="POL-SYN-AUTO-001" --form-string incident_date="2026-11-18" --form-string incident_type="collision" --form-string incident_location="Supermarket car park, Villeurbanne" --form-string description="Someone backed into the rear left of my car in a car park." --form-string estimated_amount_eur="2489.84" --form-string contact_email="voice.test@example.com" --form-string locale="en" -F damage_closeup=@data/car-damage-photos/R_Crushed_RC_136.jpg -F repair_estimate=@data/test-documents/generated/fr-estimate-missing-fields__devis-incomplet.pdf -F voice_statement=@data/manual-tests/voice-letter/voice/V4-en.wav
```

</details>

### V5

Voice only (no written description) and no photo: a person decides (C-03), nothing refused; the customer adds a photo on 'Track my claim', the claim is paid automatically and the French letter is sent.

| Screen | Value |
|---|---|
| Language | French (FR in the header) |
| Policy number | `POL-SYN-AUTO-003` |
| Date | `30/10/2026` |
| Place | Parking Bellecour, Lyon |
| What happened (event) | Accident |
| Description | (leave empty: the voice statement says it) |
| Amount you claim | 3167.93 |
| Documents: repair estimate | `data/test-documents/generated/fr-estimate-euro-sign__devis.pdf` |
| Voice statement (API only) | `data/manual-tests/voice-letter/voice/V5-fr.wav` |
| **Later**, on 'Track my claim': damage close-up | `data/car-damage-photos/F_Crushed_FC_79.jpg` |

**Say** (Thomas, 10.1 s): "Le trente octobre, en sortant du parking Bellecour, j'ai frotté tout le côté gauche de ma voiture contre un pilier en béton. Les deux portières gauches sont enfoncées et rayées."

**Heard** (French): "Le 30 octobre, en sortant du parking Belcourt, j'ai frotté tout le côté gauche de ma voiture contre un pilier en béton. Les deux portières gauche sont enfoncées et rayées."

Facts kept from the statement:

- In the voice statement the damage is: côté gauche, Les deux portières gauche.
- In the voice statement the accident happened on 30/10 (no year said).
- The voice statement describes a collision.
- The voice statement gives the place: parking Belcourt.

**Expected:** **undetermined**, needs a handler (rule 4).
Consistency: consistent.
After the later photo: **covered**, settled automatically (rule 7), pays **2,417.93 EUR**.

**Letter:** sent at once by the system, in the customer's language, and shown on 'Track my claim'.
It says: "Nous acceptons votre sinistre"; "2 417,93 €".

<details><summary>Send it through the API (from the repository root)</summary>

```bash
curl -s http://localhost:8000/claims --form-string policy_id="POL-SYN-AUTO-003" --form-string incident_date="2026-10-30" --form-string incident_type="collision" --form-string incident_location="Parking Bellecour, Lyon" --form-string description="Statement given by voice recording (see attachment)." --form-string estimated_amount_eur="3167.93" --form-string contact_email="voice.test@example.com" --form-string locale="fr" -F repair_estimate=@data/test-documents/generated/fr-estimate-euro-sign__devis.pdf -F voice_statement=@data/manual-tests/voice-letter/voice/V5-fr.wav
```

</details>

### V6

French voice, mechanical failure (excluded): refused by the contract, the letter waits for a claims handler, then names the mediator and the 2-year limit.

| Screen | Value |
|---|---|
| Language | French (FR in the header) |
| Policy number | `POL-SYN-AUTO-001` |
| Date | `16/11/2026` |
| Place | Autoroute A7, près de Valence |
| What happened (event) | Panne |
| Description | Le moteur est tombé en panne sur l'autoroute. |
| Amount you claim | 7887.23 |
| Photo 2, whole car | `data/car-damage-photos/F_Normal_FN_1.jpg` |
| Documents: repair estimate | `data/test-documents/generated/fr-estimate-2-pages__devis-long.pdf` |
| Voice statement (API only) | `data/manual-tests/voice-letter/voice/V6-fr.wav` |

**Say** (Thomas, 9.4 s): "Le seize novembre, sur l'autoroute A7, le moteur s'est arrêté d'un coup et la voiture n'a plus redémarré. Il n'y a pas eu d'accident et personne n'a été blessé."

**Heard** (French): "Le 16 novembre, sur l'autoroute A7, le moteur s'est arrêté d'un coup et la voiture n'a plus redémarré. Il n'y a pas eu d'accident et personne n'a été blessé."

Facts kept from the statement:

- In the voice statement the accident happened on 16/11 (no year said).
- The voice statement describes a breakdown.
- Nobody was hurt, says the voice statement.
- The voice statement gives the place: autoroute A7.

**Expected:** **not covered**, settled automatically (rule 3).

**Letter:** a draft until Claire Martin clicks **Sign and send**; until then the customer sees the claim as being reviewed, with no letter.
It says: "panne mécanique"; "Médiation de l'Assurance"; "article L114-1 du Code des assurances".

<details><summary>Send it through the API (from the repository root)</summary>

```bash
curl -s http://localhost:8000/claims --form-string policy_id="POL-SYN-AUTO-001" --form-string incident_date="2026-11-16" --form-string incident_type="mechanical_failure" --form-string incident_location="Autoroute A7, près de Valence" --form-string description="Le moteur est tombé en panne sur l'autoroute." --form-string estimated_amount_eur="7887.23" --form-string contact_email="voice.test@example.com" --form-string locale="fr" -F whole_car=@data/car-damage-photos/F_Normal_FN_1.jpg -F repair_estimate=@data/test-documents/generated/fr-estimate-2-pages__devis-long.pdf -F voice_statement=@data/manual-tests/voice-letter/voice/V6-fr.wav
```

</details>

### V7

A recording with no speech (background noise): kept, marked for a person to listen to, never read as facts.

| Screen | Value |
|---|---|
| Language | English |
| Policy number | `POL-SYN-AUTO-002` |
| Date | `17/11/2026` |
| Place | Place Bellecour, Lyon |
| What happened (event) | Collision |
| Description | Backing out of a space, the front left of my car touched a post. |
| Amount you claim | 2999.87 |
| Photo 1, damage close-up | `data/car-damage-photos/F_Breakage_FB_1.jpg` |
| Documents: repair estimate | `data/test-documents/generated/fr-estimate-scan__scan-devis.pdf` |
| Voice statement (API only) | `data/manual-tests/voice-letter/voice/V7-en.wav` |

**Voice:** 12.0 s of background noise, no words.

**Heard** (no language): nothing

**Expected:** any decision: this case checks the voice agent only.


<details><summary>Send it through the API (from the repository root)</summary>

```bash
curl -s http://localhost:8000/claims --form-string policy_id="POL-SYN-AUTO-002" --form-string incident_date="2026-11-17" --form-string incident_type="collision" --form-string incident_location="Place Bellecour, Lyon" --form-string description="Backing out of a space, the front left of my car touched a post." --form-string estimated_amount_eur="2999.87" --form-string contact_email="voice.test@example.com" --form-string locale="en" -F damage_closeup=@data/car-damage-photos/F_Breakage_FB_1.jpg -F repair_estimate=@data/test-documents/generated/fr-estimate-scan__scan-devis.pdf -F voice_statement=@data/manual-tests/voice-letter/voice/V7-en.wav
```

</details>
