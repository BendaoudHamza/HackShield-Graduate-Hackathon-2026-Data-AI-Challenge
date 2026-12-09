# Sujet : VeriClaim

## Probleme

Le traitement d'un sinistre demande de croiser des photos, des formulaires, des documents et parfois un enregistrement audio. L'objectif est d'accelerer ce travail sans perdre la possibilite de verifier chaque conclusion.

## Mission

Construire un prototype qui transforme un dossier de sinistre automobile en dossier de decision :

1. valider le dossier entrant ;
2. analyser au moins une ou deux modalites ;
3. ecrire les conclusions dans un EvidenceStore structure ;
4. rechercher les clauses pertinentes du contrat ;
5. calculer un risque de fraude explicable ;
6. produire une decision et, si possible, un projet de lettre ;
7. orienter les cas ambigus ou a risque vers un humain.

## Trois niveaux

### Base

Une modalite de bout en bout, une decision simple et quelques mesures chiffrees.

### Intermediaire recommande

Deux modalites, EvidenceStore, RAG contractuel avec citations, score de fraude elementaire et gestion d'au moins un cas de revue humaine.

### Avance

Chaine multimodale, orchestration parallele, arbitre aveugle aux pieces brutes, portail de revue et tableau de bord d'evaluation.

## Ce qui sera demontre

Chaque equipe doit pouvoir montrer un dossier normal et un dossier ambigu ou suspect. La demonstration doit afficher les preuves utilisees, la decision, le score de fraude et les limites connues.
