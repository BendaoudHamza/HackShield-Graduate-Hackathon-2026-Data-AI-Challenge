"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import type { FileCheck, IncidentType } from "./api";

/**
 * The customer portal in English and French. Every sentence the customer reads is here, so the two languages
 * stay complete: `fr` must have the same keys as `en` (TypeScript checks it).
 */

export type Locale = "en" | "fr";
const LOCALE_KEY = "vericlaim.locale.v1";

type Step = { label: string; sub: string; title: string; intro: string };
type Slot = { title: string; hint: string };

const en = {
  pageTitle: "VeriClaim · Declare a car claim",
  trackTitle: "VeriClaim · Track my claim",
  homeTitle: "VeriClaim · Car claims, without the paperwork",
  home: {
    nav: { how: "How it works", types: "Claim types", track: "Track my claim", insurers: "For insurers", menu: "Main menu" },
    declare: "Declare a claim",
    skip: "Skip to the content",
    eyebrow: "Car insurance claims",
    title: "Report a car claim in about five minutes.",
    sub: "Tell us what happened, take three guided photos and add your documents. Each one is checked as you go, so your claim arrives complete.",
    chips: ["Open day and night", "Your draft stays on this device", "English and French"],
    readyTitle: "Have these at hand",
    ready: [
      { title: "Your policy number", text: "It is on your insurance certificate." },
      { title: "When and where", text: "The date and the place of the incident." },
      { title: "Your phone", text: "For the three photos of the car." },
      { title: "Your documents", text: "A repair estimate or an accident report, if you have them." },
    ],
    howTitle: "How it works",
    features: [
      {
        kicker: "Guided photos",
        title: "Three photos, taken the right way",
        points: [
          "An outline on the camera shows how to frame each shot.",
          "Too dark or blurry? You are told at once, and can take it again.",
          "On a computer, upload the same photos with the same guidance.",
        ],
      },
      {
        kicker: "Documents",
        title: "Your estimate, read in seconds",
        points: [
          "Add a PDF, a scan or a photo of the paper.",
          "We read the total, the date and the garage, and say what is missing.",
          "Nothing is sent until you have checked every answer.",
        ],
      },
      {
        kicker: "Follow your claim",
        title: "Know where your claim is, at any time",
        points: [
          "Your reference is in the confirmation email.",
          "Open Track my claim with the reference and your email.",
          "Replace an unreadable file from there, without calling anyone.",
        ],
      },
    ],
    start: "Start my claim",
    typesTitle: "Whatever happened to the car",
    typesSub: "Choose what happened: we check at once whether your policy covers it.",
    insurersKicker: "For insurers",
    insurersTitle: "Every claim arrives ready to decide",
    insurersText: "Behind the form, each photo and document is read, every fact keeps its source, and the proposed decision cites the clause of the contract it rests on. A person confirms or overrides it, with a reason.",
    insurersChips: ["Facts with their source", "Contract clauses cited", "Fraud signals, never proof", "A person has the last word", "Every run logged"],
    insurersCta: "Open the insurer desk",
    faqTitle: "Questions",
    faq: [
      { q: "How long does it take?", a: "About five minutes, if you have your policy number and can take the photos." },
      { q: "Can I stop and come back later?", a: "Yes. Your answers, photos and documents stay saved on this device until you send the claim." },
      { q: "I don't have a repair estimate yet.", a: "Send your claim anyway with the amount you expect. You can add the estimate later from Track my claim." },
      { q: "Who sees my photos?", a: "They are stored with your claim and read by the people who handle it." },
    ],
    demo: "VeriClaim is a demonstration built for the HackShield Graduate Hackathon 2026. It is not a real insurer.",
    photoCredit: "Car photo: DrBimmer, comprehensive-car-damage dataset on Hugging Face (MIT licence).",
    mockStep: "Step 3 of 6",
  },
  tag: "Car claim",
  saved: "Draft saved on this device",
  savedShort: "Saved",
  claimRef: (id: string) => `Claim ${id}`,
  language: "Language",
  steps: [
    { label: "Policy and incident", sub: "Contract, date, place, contact", title: "Your policy and the incident", intro: "We check your contract as you type." },
    { label: "What happened", sub: "Written or spoken", title: "What happened?", intro: "In your own words, written or spoken. French or English." },
    { label: "Photos", sub: "Three guided photos", title: "Photos of the car", intro: "Three photos are enough. Daylight works best." },
    { label: "Documents", sub: "Estimate, accident report", title: "Your documents", intro: "A PDF, a scan or a phone photo. We read them as you add them." },
    { label: "Check and send", sub: "Review your answers", title: "Check your claim", intro: "Read your answers once more. You can change any of them before you send." },
    { label: "Sent", sub: "Follow your claim", title: "Your claim is sent", intro: "" },
  ] as Step[],
  stepState: { done: "completed", current: "current step", todo: "not started", skipped: "not needed" },
  railTitle: "Your claim",
  railTime: "About 5 minutes. You can stop and come back later: your answers stay on this device.",
  railFiles: "Each file is checked as soon as you add it, so you can fix a problem before you send.",
  railSent: "Keep your reference. You can follow your claim at any time with it and your email.",
  stepOf: (n: number, total: number) => `Step ${n} of ${total}`,
  required: "required",
  requiredNote: "Fields marked * are required.",
  back: "Back",
  continue: "Continue",
  send: "Send my claim",
  sending: "Sending…",
  startAgain: "Declare another claim",
  fixFields: (n: number) => (n === 1 ? "One answer needs your attention." : `${n} answers need your attention.`),
  needPolicy: "Enter your policy number.",
  needDate: "Enter the date of the incident.",
  badDate: "Enter a real date, as day/month/year.",
  futureDate: "The date can't be in the future.",
  needPlace: "Tell us where it happened.",
  needType: "Choose what happened to the car.",
  needEmail: "Enter your email address.",
  badEmail: "Enter a valid email address, like name@example.com.",
  badPhone: "Enter a valid phone number, or leave it empty.",
  policyStillChecking: "Wait a moment: we are still checking your policy.",
  needStory: "Tell us what happened: at least 30 characters, or record it.",
  storyHint: "Tell us where, when and which part of the car.",
  waitDocs: "Wait a moment: your documents are still being read.",
  waitPhotos: "Wait a moment: your photos are still being checked.",
  removeUnsupported: (name: string) => `Remove ${name}: we can't read this type of file.`,
  tooLong: (max: number) => `Use at most ${max.toLocaleString("en-GB")} characters.`,
  amountTooHigh: (max: number) => `The amount can't be above ${max.toLocaleString("en-GB")} €.`,
  policyUnknown: (id: string) => `We can't find the policy ${id}. Check the number on your certificate.`,
  needAmount: "Enter the amount you claim.",
  badAmount: "Enter an amount above 0, like 1850 or 1850,50.",
  photoNeedsRetake: (names: string[]) =>
    names.length === 1 ? `${names[0]} needs to be retaken. Continue anyway?` : `${names.join(" and ")} need to be retaken. Continue anyway?`,
  continueAnyway: "Continue anyway",
  retakeFirst: "Take it again",
  notSentYet: "Your claim is not sent yet. Check your answers, then press Send my claim.",
  sendFailed: (why: string) => `Your claim was not sent (${why}). Check your connection and try again.`,
  networkError: "network error",

  policyNumber: "Policy number",
  policyHint: "Printed on your insurance certificate, for example POL-SYN-AUTO-001.",
  incidentDate: "Date of the incident",
  datePlaceholder: "dd/mm/yyyy",
  openCalendar: "Open the calendar",
  place: "Where did it happen?",
  placePlaceholder: "Street, car park, town",
  eventQuestion: "What happened to the car?",
  events: {
    collision: { label: "Collision", hint: "With a vehicle, an object or a wall" },
    theft: { label: "Theft", hint: "The car or parts of it were stolen" },
    glass: { label: "Broken glass", hint: "Windscreen or windows" },
    mechanical_failure: { label: "Breakdown", hint: "It stopped working, with no impact" },
  } as Record<IncidentType, { label: string; hint: string }>,
  covered: {
    collision: "Collision damage is covered.",
    theft: "Theft is covered.",
    glass: "Broken glass is covered.",
    mechanical_failure: "Breakdown is covered.",
  } as Record<IncidentType, string>,
  notCovered: {
    collision: "Collision damage is not covered by this policy.",
    theft: "Theft is not covered by this policy.",
    glass: "Broken glass is not covered by this policy.",
    mechanical_failure: "A breakdown without a collision is not covered by this policy.",
  } as Record<IncidentType, string>,
  notCoveredMore: "You can still send your claim: an advisor will look at it.",
  notCoveredTag: "Not covered",
  checkingPolicy: "Checking your policy…",
  policyCheckFailed: (why: string) => `We could not check your policy right now (${why}). You can go on: an advisor will check it.`,
  policyNotFound: "We didn't find this policy number.",
  policyNotFoundText: "Check it on your certificate: a claim can only be sent with a policy number we know.",
  policyNotActive: (day: string) => `Policy found, but not active on ${day}.`,
  policyRuns: (from: string, to: string) => `It runs from ${from} to ${to}.`,
  policyFound: "Policy found.",
  activeOn: (day: string) => `Active on ${day}.`,
  deductible: (amount: string) => `Your deductible is ${amount}.`,
  contactTitle: "How can we reach you?",
  contactIntro: "We send your confirmation and our decision here.",
  email: "Email",
  phone: "Phone",
  optional: "Optional",

  description: "Your description",
  descriptionPlaceholder: "What happened, and which part of the car is damaged?",
  charCount: (n: number) => `${n} / 5000`,
  charsMissing: (n: number) => `${n} more character${n === 1 ? "" : "s"} needed`,
  or: "or",
  voiceTitle: "Record a voice statement",
  voiceIdle: "Press the microphone and speak, up to 3 minutes. Press again to stop.",
  recording: (t: string) => `Recording · ${t}`,
  voiceDone: (t: string) => `Voice statement · ${t}`,
  clearAudio: "Delete the recording",
  micError: "We could not use your microphone. Check the browser permission, or write your description.",
  voicePrivacy: "Your recording is turned into text so an advisor can read it. It is not shared outside VeriClaim.",
  recordAria: "Record a voice statement",
  stopAria: "Stop recording",

  photoSlots: {
    damage_closeup: { title: "The damage, close up", hint: "Fill the frame with the damaged part." },
    whole_car: { title: "The whole car", hint: "Step back until the whole damaged side is in the photo." },
    number_plate: { title: "The number plate", hint: "Every letter and number must be readable." },
  } as Record<string, Slot>,
  photoN: (n: number) => `Photo ${n}`,
  photoOk: "Looks good",
  addPhoto: "Add a photo",
  replacePhoto: "Replace",
  removePhoto: "Remove",
  retakePhoto: "Take it again",
  checking: "Checking…",
  couldNotCheck: (why: string) => `Could not be checked (${why}).`,
  photosOptional: "Photos are optional, but a claim with photos is decided much faster.",
  photoOf: (n: number, total: number, title: string) => `Photo ${n} of ${total}: ${title.charAt(0).toLowerCase()}${title.slice(1)}`,
  photoList: "The photos we need",
  photoShort: { damage_closeup: "Damage", whole_car: "Whole car", number_plate: "Plate" } as Record<string, string>,
  photoState: { done: "done", todo: "to take", retake: "to take again", current: "current" },
  openCamera: "Open the camera",
  choosePhoto: "Choose from my photos",
  uploadPhoto: "Upload a photo",
  dropPhoto: "or drop it on the example",
  example: "Example: how to frame it",
  takePhoto: "Take the photo",
  cancel: "Cancel",
  cameraStarting: "Starting the camera…",
  turnPhone: "Turn your phone sideways.",
  nextPhoto: "Next photo",
  photoAdded: "Photo added.",
  photoAria: (title: string) => `Your photo: ${title}`,

  dropTitle: "Drop your documents here",
  dropReading: "Reading your document…",
  dropOr: "or",
  browse: "choose files",
  dropTypes: "PDF, scan or photo · several at once",
  docRows: {
    repair_estimate: { title: "Repair estimate", hint: "From your garage" },
    constat: { title: "Accident report (constat amiable)", hint: "Only if another vehicle was involved" },
    garage_invoice: { title: "Garage invoice", hint: "After the repair" },
  } as Record<string, Slot>,
  recommended: "Recommended",
  addLater: "Optional now — you can add it later",
  recommendedLater: "Recommended — you can add it later",
  reading: "Reading…",
  remove: (what: string) => `Remove ${what}`,
  amountLabel: "Amount you claim",
  amountHint: "Filled from your repair estimate. You can change it.",
  amountFromEstimate: (amount: string) => `Your repair estimate says ${amount}.`,
  addFile: "Add",
  amountHintEmpty: "In euros. If you have a repair estimate, add it above: we fill this in from it.",
  estimateRecommended: "A repair estimate is recommended: without one, an advisor must check the amount.",
  uploadFailed: "The upload failed.",

  reviewPolicy: "Policy and incident",
  reviewStory: "What happened",
  reviewPhotos: "Photos",
  reviewDocuments: "Documents and amount",
  reviewContact: "Contact",
  edit: "Edit",
  editSection: (what: string) => `Edit: ${what}`,
  noPhotos: "No photo",
  noDocuments: "No document",
  voiceAttached: (t: string) => `Voice statement (${t})`,
  needsRetake: "needs to be taken again",
  reviewConsent: "By sending, you confirm that your answers are true to the best of your knowledge.",

  sentAt: (when: string) => `Sent on ${when}`,
  reference: "Your reference",
  copy: "Copy",
  copied: "Copied",
  confirmationSent: (email: string) => `We sent a confirmation to ${email}.`,
  timelineReceived: "Received",
  filesNone: "No files yet.",
  filesOk: (n: number) => (n === 1 ? "1 file, readable." : `${n} files, all readable.`),
  filesSome: (n: number, bad: number) => `${n} files, ${bad} could not be read well.`,
  timelineChecking: "Being reviewed",
  timelineCheckingText: "Your photos, estimate and statement are compared with your contract.",
  timelineAdvisor: "Checked by an advisor",
  timelineAdvisorText: "Some details need a person. An advisor will contact you if anything is needed.",
  timelineExpert: "Expert assigned",
  timelineExpertTodo: "Only if the damage needs it: an expert looks at your car.",
  timelineExpertNow: (who: string | null) =>
    `${who ?? "An expert"} will look at your car. You may be called to arrange a visit.`,
  timelineExpertDone: "An expert looked at your car.",
  timelineDecisionAfterExpert: "After the expert's visit and report.",
  timelineExpertSkipped: "Not needed for your claim.",
  timelineDecision: "Decision",
  timelineDecisionText: "Usually within minutes. A claim checked by an advisor can take 2 working days.",
  decisionCovered: (amount: string | null) => (amount ? `Accepted: we will pay ${amount}.` : "Accepted."),
  decisionNotCovered: "Not covered by your contract. Our letter explains why.",
  advisorLooksAt: "What the advisor will look at",
  unreadableTitle: "These files could not be read well",
  unreadableText: "Send a better one now: it helps us decide faster.",
  replaceFile: "Send a new one",
  replacing: "Sending…",
  replaced: "Thank you, we received the new file.",
  stillMissing: (what: string) => `Still missing: ${what}. Add it when you have it: it helps us decide faster.`,
  addMissing: "Add it now",
  laterDocsTitle: "Documents you can still send",
  laterDocsText: "An accident report or the garage invoice, when you have them.",
  missing: { damage_photo: "a photo of the damage", repair_estimate: "the repair estimate" } as Record<string, string>,
  and: "and",
  emailNote: "We will email you, and you can follow your claim here at any time.",
  trackLink: "Track my claim",

  trackHeading: "Track my claim",
  trackIntro: "Enter the reference of your claim and the email you gave when you sent it.",
  trackReference: "Reference",
  needReference: "Enter the reference of your claim, as in your confirmation email.",
  trackReferencePlaceholder: "CLM-WEB-…",
  trackButton: "Show my claim",
  trackLooking: "Looking…",
  trackNotFound: "We found no claim with this reference and this email. Check both, they must match.",
  trackStatus: "Where your claim is",
  trackLive: (time: string) => `This page updates by itself until the decision. Last checked ${time}.`,
  trackMoved: (stage: string) => `Your claim has moved on: ${stage}.`,
  trackFiles: "Your files",
  trackNewClaim: "Declare a new claim",
  fileReadable: "readable",
  fileUnreadable: "could not be read well",

  // Upload progress (one bar per file, and one for the claim when it is sent)
  upSending: "Uploading…",
  upChecking: "Uploaded. Checking it…",
  upDone: "Uploaded and checked",
  upFix: "Uploaded, but it needs fixing",
  upFailed: (why: string) => `Not checked (${why}). It is kept and will be sent with your claim.`,
  upDocFailed: (name: string, why: string) => `${name} was not uploaded (${why}). Add it again.`,
  checkAgain: "Check again",
  dismiss: "Dismiss",
  sendProgress: (sent: string, total: string) => `Sending your claim: ${sent} of ${total}`,
  sendChecking: "Sent. We are checking your files…",
  received: "Received and readable",
  receivedFix: "Received, but it could not be read well",
  size: (mb: number) => `${mb.toFixed(1)} MB`,
  letterTitle: "Our letter",
  letterSent: (when: string) => `Sent on ${when}, also by email.`,

  notes: {
    looks_good: "Looks good",
    car_found: "Looks good: we can see the car.",
    damage_found: "Looks good: we can see the damage.",
    plate_found: "Looks good: the plate can be read.",
    no_car: "We can't see a car in this photo. Take it again with the car in the frame.",
    no_damage: "We can't see damage in this photo. Get closer to the damaged part.",
    no_plate: "We can't see a number plate in this photo. Take it again, facing the plate.",
    plate_unreadable: "The plate is too small or blurred to read. Get closer and hold still.",
    photo_unreadable: "We could not open this photo. Please take it again.",
    too_dark: "Too dark. Take it again in better light.",
    blank: "The photo looks blank. Please take it again.",
    too_small: "The photo is too small. Take it again, closer.",
    too_blurry: "The photo looks blurry. Hold the phone still and take it again.",
    doc_not_document: "This doesn't look like a document. Take a photo of the paper, flat and well lit.",
    doc_photo_unread: "Photo of the document received. It is read after you send it: type the amount below.",
    doc_scanned_unread: "Scanned document received. It is read after you send it: type the amount below.",
    doc_wrong_kind: "This doesn't look like the right document. Check you chose the right file.",
    doc_no_total: "We can't find a total in this document. Send the full estimate, or type the amount.",
    doc_received: "Document received",
    voice: "Voice statement received",
    unsupported: "This file type is not supported.",
    pdfLocked: "This PDF is password protected.",
    pdfOpen: "We could not open this PDF.",
    empty: "This document is empty.",
    read: (amount: string, day: string | null, missing: string[]) =>
      `Read: ${amount}${day ? ` · dated ${day}` : ""}${missing.length ? ` · no ${missing.join(", no ")} found` : ""}`,
    fields: { total: "total", date: "date", issuer: "garage name" } as Record<string, string>,
  },
};

type Dict = typeof en;

const fr: Dict = {
  pageTitle: "VeriClaim · Déclarer un sinistre auto",
  trackTitle: "VeriClaim · Suivre ma déclaration",
  homeTitle: "VeriClaim · Vos sinistres auto, sans paperasse",
  home: {
    nav: { how: "Comment ça marche", types: "Types de sinistre", track: "Suivre ma déclaration", insurers: "Pour les assureurs", menu: "Menu principal" },
    declare: "Déclarer un sinistre",
    skip: "Aller au contenu",
    eyebrow: "Sinistres automobiles",
    title: "Déclarez un sinistre auto en cinq minutes environ.",
    sub: "Racontez ce qui s'est passé, prenez trois photos guidées et ajoutez vos documents. Chacun est vérifié au fur et à mesure : votre dossier arrive complet.",
    chips: ["Ouvert jour et nuit", "Votre brouillon reste sur cet appareil", "Français et anglais"],
    readyTitle: "Préparez",
    ready: [
      { title: "Votre numéro de contrat", text: "Il figure sur votre attestation d'assurance." },
      { title: "Quand et où", text: "La date et le lieu du sinistre." },
      { title: "Votre téléphone", text: "Pour les trois photos du véhicule." },
      { title: "Vos documents", text: "Un devis de réparation ou un constat amiable, si vous les avez." },
    ],
    howTitle: "Comment ça marche",
    features: [
      {
        kicker: "Photos guidées",
        title: "Trois photos, bien cadrées",
        points: [
          "Un contour sur l'appareil photo montre comment cadrer chaque prise.",
          "Trop sombre ou floue ? Vous le savez tout de suite et pouvez la reprendre.",
          "Sur ordinateur, importez les mêmes photos avec les mêmes conseils.",
        ],
      },
      {
        kicker: "Documents",
        title: "Votre devis, lu en quelques secondes",
        points: [
          "Ajoutez un PDF, un scan ou une photo de la feuille.",
          "Nous lisons le total, la date et le garage, et signalons ce qui manque.",
          "Rien n'est envoyé avant que vous ayez vérifié chaque réponse.",
        ],
      },
      {
        kicker: "Suivi",
        title: "Sachez où en est votre dossier, à tout moment",
        points: [
          "Votre référence est dans l'e-mail de confirmation.",
          "Ouvrez Suivre ma déclaration avec la référence et votre e-mail.",
          "Remplacez un fichier illisible depuis cette page, sans appeler personne.",
        ],
      },
    ],
    start: "Commencer ma déclaration",
    typesTitle: "Quoi qu'il soit arrivé au véhicule",
    typesSub: "Choisissez ce qui s'est passé : nous vérifions aussitôt si votre contrat le couvre.",
    insurersKicker: "Pour les assureurs",
    insurersTitle: "Chaque dossier arrive prêt à être décidé",
    insurersText: "Derrière le formulaire, chaque photo et chaque document est lu, chaque fait garde sa source, et la décision proposée cite la clause du contrat sur laquelle elle repose. Une personne la confirme ou la modifie, avec un motif.",
    insurersChips: ["Des faits avec leur source", "Les clauses du contrat citées", "Des signaux de fraude, jamais une preuve", "Une personne a le dernier mot", "Chaque traitement journalisé"],
    insurersCta: "Ouvrir l'espace assureur",
    faqTitle: "Questions",
    faq: [
      { q: "Combien de temps cela prend-il ?", a: "Environ cinq minutes, si vous avez votre numéro de contrat et pouvez prendre les photos." },
      { q: "Puis-je m'arrêter et reprendre plus tard ?", a: "Oui. Vos réponses, photos et documents restent enregistrés sur cet appareil jusqu'à l'envoi." },
      { q: "Je n'ai pas encore de devis de réparation.", a: "Envoyez quand même votre déclaration avec le montant attendu. Vous pourrez ajouter le devis plus tard depuis Suivre ma déclaration." },
      { q: "Qui voit mes photos ?", a: "Elles sont enregistrées avec votre dossier et consultées par les personnes qui le traitent." },
    ],
    demo: "VeriClaim est une démonstration réalisée pour le HackShield Graduate Hackathon 2026. Ce n'est pas un véritable assureur.",
    photoCredit: "Photo du véhicule : DrBimmer, jeu de données comprehensive-car-damage sur Hugging Face (licence MIT).",
    mockStep: "Étape 3 sur 6",
  },
  tag: "Déclaration de sinistre auto",
  saved: "Brouillon enregistré sur cet appareil",
  savedShort: "Enregistré",
  claimRef: (id) => `Dossier ${id}`,
  language: "Langue",
  steps: [
    { label: "Contrat et sinistre", sub: "Contrat, date, lieu, contact", title: "Votre contrat et le sinistre", intro: "Nous vérifions votre contrat pendant la saisie." },
    { label: "Ce qui s'est passé", sub: "À l'écrit ou à l'oral", title: "Que s'est-il passé ?", intro: "Avec vos mots, à l'écrit ou à l'oral. En français ou en anglais." },
    { label: "Photos", sub: "Trois photos guidées", title: "Photos du véhicule", intro: "Trois photos suffisent. La lumière du jour est idéale." },
    { label: "Documents", sub: "Devis, constat", title: "Vos documents", intro: "PDF, scan ou photo prise au téléphone. Nous les lisons dès que vous les ajoutez." },
    { label: "Vérifier et envoyer", sub: "Relire vos réponses", title: "Vérifiez votre déclaration", intro: "Relisez vos réponses. Vous pouvez encore modifier chacune avant l'envoi." },
    { label: "Envoyée", sub: "Suivre votre dossier", title: "Votre déclaration est envoyée", intro: "" },
  ],
  stepState: { done: "terminée", current: "étape en cours", todo: "pas commencée", skipped: "pas nécessaire" },
  railTitle: "Votre déclaration",
  railTime: "Environ 5 minutes. Vous pouvez vous arrêter et revenir plus tard : vos réponses restent sur cet appareil.",
  railFiles: "Chaque fichier est vérifié dès son ajout : vous pouvez corriger un problème avant l'envoi.",
  railSent: "Gardez votre référence. Avec elle et votre e-mail, vous pouvez suivre votre dossier à tout moment.",
  stepOf: (n, total) => `Étape ${n} sur ${total}`,
  required: "obligatoire",
  requiredNote: "Les champs marqués * sont obligatoires.",
  back: "Retour",
  continue: "Continuer",
  send: "Envoyer ma déclaration",
  sending: "Envoi…",
  startAgain: "Déclarer un autre sinistre",
  fixFields: (n) => (n === 1 ? "Une réponse demande votre attention." : `${n} réponses demandent votre attention.`),
  needPolicy: "Saisissez votre numéro de contrat.",
  needDate: "Saisissez la date du sinistre.",
  badDate: "Saisissez une date réelle, au format jour/mois/année.",
  futureDate: "La date ne peut pas être dans le futur.",
  needPlace: "Indiquez où cela s'est passé.",
  needType: "Choisissez ce qui est arrivé au véhicule.",
  needEmail: "Saisissez votre adresse e-mail.",
  badEmail: "Saisissez une adresse e-mail valide, comme nom@exemple.fr.",
  badPhone: "Saisissez un numéro de téléphone valide, ou laissez le champ vide.",
  policyStillChecking: "Un instant : nous vérifions encore votre contrat.",
  needStory: "Dites-nous ce qui s'est passé : au moins 30 caractères, ou enregistrez-vous.",
  storyHint: "Dites-nous où, quand et quelle partie du véhicule.",
  waitDocs: "Un instant : vos documents sont en cours de lecture.",
  waitPhotos: "Un instant : vos photos sont en cours de vérification.",
  removeUnsupported: (name) => `Retirez ${name} : nous ne pouvons pas lire ce type de fichier.`,
  tooLong: (max) => `Utilisez au plus ${max.toLocaleString("fr-FR")} caractères.`,
  amountTooHigh: (max) => `Le montant ne peut pas dépasser ${max.toLocaleString("fr-FR")} €.`,
  policyUnknown: (id) => `Nous ne trouvons pas le contrat ${id}. Vérifiez le numéro sur votre attestation.`,
  needAmount: "Saisissez le montant demandé.",
  badAmount: "Saisissez un montant supérieur à 0, comme 1850 ou 1850,50.",
  photoNeedsRetake: (names) => {
    const list = names.join(" et ");
    const text = names.length === 1 ? `${list} est à reprendre.` : `${list} sont à reprendre.`;
    return `${text.charAt(0).toUpperCase()}${text.slice(1)} Continuer quand même ?`;
  },
  continueAnyway: "Continuer quand même",
  retakeFirst: "La reprendre",
  notSentYet: "Votre déclaration n'est pas encore envoyée. Vérifiez vos réponses, puis appuyez sur Envoyer ma déclaration.",
  sendFailed: (why) => `Votre déclaration n'a pas été envoyée (${why}). Vérifiez votre connexion et réessayez.`,
  networkError: "erreur réseau",

  policyNumber: "Numéro de contrat",
  policyHint: "Indiqué sur votre attestation d'assurance, par exemple POL-SYN-AUTO-001.",
  incidentDate: "Date du sinistre",
  datePlaceholder: "jj/mm/aaaa",
  openCalendar: "Ouvrir le calendrier",
  place: "Où cela s'est-il passé ?",
  placePlaceholder: "Rue, parking, ville",
  eventQuestion: "Qu'est-il arrivé au véhicule ?",
  events: {
    collision: { label: "Accident", hint: "Avec un véhicule, un objet ou un mur" },
    theft: { label: "Vol", hint: "Le véhicule ou des pièces ont été volés" },
    glass: { label: "Bris de glace", hint: "Pare-brise ou vitres" },
    mechanical_failure: { label: "Panne", hint: "Il ne fonctionne plus, sans choc" },
  },
  covered: {
    collision: "Les dommages d'accident sont couverts.",
    theft: "Le vol est couvert.",
    glass: "Le bris de glace est couvert.",
    mechanical_failure: "La panne est couverte.",
  },
  notCovered: {
    collision: "Les dommages d'accident ne sont pas couverts par ce contrat.",
    theft: "Le vol n'est pas couvert par ce contrat.",
    glass: "Le bris de glace n'est pas couvert par ce contrat.",
    mechanical_failure: "Une panne sans accident n'est pas couverte par ce contrat.",
  },
  notCoveredMore: "Vous pouvez tout de même envoyer votre déclaration : un conseiller l'examinera.",
  notCoveredTag: "Non couvert",
  checkingPolicy: "Vérification de votre contrat…",
  policyCheckFailed: (why) => `Nous ne pouvons pas vérifier votre contrat pour le moment (${why}). Vous pouvez continuer : un conseiller le vérifiera.`,
  policyNotFound: "Nous n'avons pas trouvé ce numéro de contrat.",
  policyNotFoundText: "Vérifiez-le sur votre attestation : une déclaration ne peut être envoyée qu'avec un numéro de contrat connu.",
  policyNotActive: (day) => `Contrat trouvé, mais pas en vigueur le ${day}.`,
  policyRuns: (from, to) => `Il court du ${from} au ${to}.`,
  policyFound: "Contrat trouvé.",
  activeOn: (day) => `En vigueur le ${day}.`,
  deductible: (amount) => `Votre franchise est de ${amount}.`,
  contactTitle: "Comment vous joindre ?",
  contactIntro: "Nous y envoyons votre confirmation et notre décision.",
  email: "E-mail",
  phone: "Téléphone",
  optional: "Facultatif",

  description: "Votre récit",
  descriptionPlaceholder: "Que s'est-il passé, et quelle partie du véhicule est endommagée ?",
  charCount: (n) => `${n} / 5000`,
  charsMissing: (n) => `Encore ${n} caractère${n === 1 ? "" : "s"}`,
  or: "ou",
  voiceTitle: "Enregistrer un message vocal",
  voiceIdle: "Appuyez sur le micro et parlez, 3 minutes au plus. Appuyez à nouveau pour arrêter.",
  recording: (t) => `Enregistrement · ${t}`,
  voiceDone: (t) => `Message vocal · ${t}`,
  clearAudio: "Supprimer l'enregistrement",
  micError: "Impossible d'utiliser votre micro. Vérifiez l'autorisation du navigateur, ou écrivez votre récit.",
  voicePrivacy: "Votre enregistrement est transcrit pour qu'un conseiller puisse le lire. Il n'est pas partagé en dehors de VeriClaim.",
  recordAria: "Enregistrer un message vocal",
  stopAria: "Arrêter l'enregistrement",

  photoSlots: {
    damage_closeup: { title: "Le dommage, de près", hint: "Cadrez la partie endommagée en entier." },
    whole_car: { title: "Le véhicule entier", hint: "Reculez jusqu'à voir tout le côté endommagé." },
    number_plate: { title: "La plaque d'immatriculation", hint: "Chaque lettre et chiffre doit être lisible." },
  },
  photoN: (n) => `la photo ${n}`,
  photoOk: "Bonne photo",
  addPhoto: "Ajouter une photo",
  replacePhoto: "Remplacer",
  removePhoto: "Retirer",
  retakePhoto: "La reprendre",
  checking: "Vérification…",
  couldNotCheck: (why) => `Vérification impossible (${why}).`,
  photosOptional: "Les photos sont facultatives, mais un dossier avec photos est traité bien plus vite.",
  photoOf: (n, total, title) => `Photo ${n} sur ${total} : ${title.charAt(0).toLowerCase()}${title.slice(1)}`,
  photoList: "Les photos à prendre",
  photoShort: { damage_closeup: "Dommage", whole_car: "Véhicule", number_plate: "Plaque" },
  photoState: { done: "faite", todo: "à prendre", retake: "à reprendre", current: "en cours" },
  openCamera: "Ouvrir l'appareil photo",
  choosePhoto: "Choisir dans mes photos",
  uploadPhoto: "Importer une photo",
  dropPhoto: "ou déposez-la sur l'exemple",
  example: "Exemple : comment cadrer",
  takePhoto: "Prendre la photo",
  cancel: "Annuler",
  cameraStarting: "Ouverture de l'appareil photo…",
  turnPhone: "Tournez votre téléphone à l'horizontale.",
  nextPhoto: "Photo suivante",
  photoAdded: "Photo ajoutée.",
  photoAria: (title) => `Votre photo : ${title}`,

  dropTitle: "Déposez vos documents ici",
  dropReading: "Lecture de votre document…",
  dropOr: "ou",
  browse: "choisissez des fichiers",
  dropTypes: "PDF, scan ou photo · plusieurs à la fois",
  docRows: {
    repair_estimate: { title: "Devis de réparation", hint: "Établi par votre garage" },
    constat: { title: "Constat amiable", hint: "Seulement si un autre véhicule est impliqué" },
    garage_invoice: { title: "Facture du garage", hint: "Après la réparation" },
  },
  recommended: "Conseillé",
  addLater: "Facultatif maintenant — vous pourrez l'ajouter plus tard",
  recommendedLater: "Conseillé — vous pourrez l'ajouter plus tard",
  reading: "Lecture…",
  remove: (what) => `Retirer ${what}`,
  amountLabel: "Montant demandé",
  amountHint: "Repris de votre devis. Vous pouvez le modifier.",
  amountFromEstimate: (amount) => `Votre devis indique ${amount}.`,
  addFile: "Ajouter",
  amountHintEmpty: "En euros. Si vous avez un devis, ajoutez-le ci-dessus : nous remplissons ce champ à partir de lui.",
  estimateRecommended: "Un devis est conseillé : sans lui, un conseiller doit vérifier le montant.",
  uploadFailed: "L'envoi du fichier a échoué.",

  reviewPolicy: "Contrat et sinistre",
  reviewStory: "Ce qui s'est passé",
  reviewPhotos: "Photos",
  reviewDocuments: "Documents et montant",
  reviewContact: "Contact",
  edit: "Modifier",
  editSection: (what) => `Modifier : ${what}`,
  noPhotos: "Aucune photo",
  noDocuments: "Aucun document",
  voiceAttached: (t) => `Message vocal (${t})`,
  needsRetake: "à reprendre",
  reviewConsent: "En envoyant, vous confirmez que vos réponses sont exactes à votre connaissance.",

  sentAt: (when) => `Envoyée le ${when}`,
  reference: "Votre référence",
  copy: "Copier",
  copied: "Copié",
  confirmationSent: (email) => `Nous avons envoyé une confirmation à ${email}.`,
  timelineReceived: "Reçue",
  filesNone: "Aucun fichier pour le moment.",
  filesOk: (n) => (n === 1 ? "1 fichier, lisible." : `${n} fichiers, tous lisibles.`),
  filesSome: (n, bad) => `${n} fichiers, dont ${bad} difficile${bad > 1 ? "s" : ""} à lire.`,
  timelineChecking: "En cours d'examen",
  timelineCheckingText: "Vos photos, votre devis et votre récit sont comparés à votre contrat.",
  timelineAdvisor: "Vérifiée par un conseiller",
  timelineAdvisorText: "Certains points demandent l'avis d'une personne. Un conseiller vous contactera si nécessaire.",
  timelineExpert: "Expert missionné",
  timelineExpertTodo: "Seulement si le dommage le demande : un expert examine votre véhicule.",
  timelineExpertNow: (who) =>
    `${who ?? "Un expert"} va examiner votre véhicule. Vous pourrez être contacté pour fixer un rendez-vous.`,
  timelineExpertDone: "Un expert a examiné votre véhicule.",
  timelineDecisionAfterExpert: "Après la visite et le rapport de l'expert.",
  timelineExpertSkipped: "Pas nécessaire pour votre dossier.",
  timelineDecision: "Décision",
  timelineDecisionText: "En général en quelques minutes. Un dossier vérifié par un conseiller peut prendre 2 jours ouvrés.",
  decisionCovered: (amount) => (amount ? `Acceptée : nous vous verserons ${amount}.` : "Acceptée."),
  decisionNotCovered: "Non couvert par votre contrat. Notre courrier explique pourquoi.",
  advisorLooksAt: "Ce que le conseiller va vérifier",
  unreadableTitle: "Ces fichiers sont difficiles à lire",
  unreadableText: "Envoyez-en un meilleur maintenant : cela accélère la décision.",
  replaceFile: "En envoyer un nouveau",
  replacing: "Envoi…",
  replaced: "Merci, nous avons reçu le nouveau fichier.",
  stillMissing: (what) => `Il manque encore ${what}. Ajoutez-le dès que possible : cela accélère la décision.`,
  addMissing: "L'ajouter maintenant",
  laterDocsTitle: "Documents que vous pouvez encore envoyer",
  laterDocsText: "Un constat amiable ou la facture du garage, dès que vous les avez.",
  missing: { damage_photo: "une photo du dommage", repair_estimate: "le devis de réparation" },
  and: "et",
  emailNote: "Nous vous écrirons par e-mail, et vous pouvez suivre votre dossier ici à tout moment.",
  trackLink: "Suivre ma déclaration",

  trackHeading: "Suivre ma déclaration",
  trackIntro: "Saisissez la référence de votre dossier et l'e-mail donné lors de l'envoi.",
  trackReference: "Référence",
  needReference: "Saisissez la référence de votre dossier, comme dans votre e-mail de confirmation.",
  trackReferencePlaceholder: "CLM-WEB-…",
  trackButton: "Afficher mon dossier",
  trackLooking: "Recherche…",
  trackNotFound: "Aucun dossier ne correspond à cette référence et cet e-mail. Vérifiez les deux : ils doivent correspondre.",
  trackStatus: "Où en est votre dossier",
  trackLive: (time) => `Cette page se met à jour toute seule jusqu'à la décision. Dernière vérification : ${time}.`,
  trackMoved: (stage) => `Votre dossier a avancé : ${stage}.`,
  trackFiles: "Vos fichiers",
  trackNewClaim: "Déclarer un nouveau sinistre",
  fileReadable: "lisible",
  fileUnreadable: "difficile à lire",

  upSending: "Envoi…",
  upChecking: "Envoyé. Vérification…",
  upDone: "Envoyé et vérifié",
  upFix: "Envoyé, mais à corriger",
  upFailed: (why) => `Non vérifié (${why}). Il est conservé et sera envoyé avec votre déclaration.`,
  upDocFailed: (name, why) => `${name} n'a pas été envoyé (${why}). Ajoutez-le à nouveau.`,
  checkAgain: "Vérifier à nouveau",
  dismiss: "Fermer",
  sendProgress: (sent, total) => `Envoi de votre déclaration : ${sent} sur ${total}`,
  sendChecking: "Envoyé. Nous vérifions vos fichiers…",
  received: "Reçu et lisible",
  receivedFix: "Reçu, mais difficile à lire",
  size: (mb) => `${mb.toFixed(1).replace(".", ",")} Mo`,
  letterTitle: "Notre courrier",
  letterSent: (when) => `Envoyé le ${when}, aussi par e-mail.`,

  notes: {
    looks_good: "Photo nette",
    car_found: "Bonne photo : on voit le véhicule.",
    damage_found: "Bonne photo : on voit le dommage.",
    plate_found: "Bonne photo : la plaque est lisible.",
    no_car: "Nous ne voyons pas de véhicule sur cette photo. Reprenez-la avec le véhicule dans le cadre.",
    no_damage: "Nous ne voyons pas de dommage sur cette photo. Rapprochez-vous de la partie endommagée.",
    no_plate: "Nous ne voyons pas de plaque sur cette photo. Reprenez-la face à la plaque.",
    plate_unreadable: "La plaque est trop petite ou floue. Rapprochez-vous et restez immobile.",
    photo_unreadable: "Impossible d'ouvrir cette photo. Reprenez-la.",
    too_dark: "Trop sombre. Reprenez-la avec plus de lumière.",
    blank: "La photo semble vide. Reprenez-la.",
    too_small: "La photo est trop petite. Reprenez-la de plus près.",
    too_blurry: "La photo semble floue. Tenez le téléphone immobile et reprenez-la.",
    doc_not_document: "Cela ne ressemble pas à un document. Photographiez la feuille à plat, bien éclairée.",
    doc_photo_unread: "Photo du document reçue. Elle est lue après l'envoi : saisissez le montant ci-dessous.",
    doc_scanned_unread: "Document scanné reçu. Il est lu après l'envoi : saisissez le montant ci-dessous.",
    doc_wrong_kind: "Cela ne ressemble pas au bon document. Vérifiez le fichier choisi.",
    doc_no_total: "Nous ne trouvons pas de total dans ce document. Envoyez le devis complet, ou saisissez le montant.",
    doc_received: "Document reçu",
    voice: "Message vocal reçu",
    unsupported: "Ce type de fichier n'est pas accepté.",
    pdfLocked: "Ce PDF est protégé par un mot de passe.",
    pdfOpen: "Impossible d'ouvrir ce PDF.",
    empty: "Ce document est vide.",
    read: (amount, day, missing) =>
      `Lu : ${amount}${day ? ` · daté du ${day}` : ""}${missing.length ? ` · ${missing.join(", ")} introuvable${missing.length > 1 ? "s" : ""}` : ""}`,
    fields: { total: "total", date: "date", issuer: "nom du garage" },
  },
};

const DICTS: Record<Locale, Dict> = { en, fr };

interface I18n {
  locale: Locale;
  setLocale: (l: Locale) => void;
  t: Dict;
  /** '2026-11-17' -> '17 Nov 2026' / '17 nov. 2026', read as a local date so it never moves by a day. */
  day: (iso: string) => string;
  /** '2026-11-17' -> 'Tuesday 17 November 2026' / 'mardi 17 novembre 2026', to confirm a date picked. */
  longDay: (iso: string) => string;
  /** 1850 -> '€1,850' / '1 850 €'; another currency when given ('MAD'). */
  money: (amount: number, currency?: string | null) => string;
  /** A date and time, for example 'Sent on 18 Nov 2026, 09:30'. */
  dateTime: (iso: string) => string;
  /** The sentence for a file check, in the customer's language (the backend writes English and a code). */
  note: (check: FileCheck) => string;
}

const Ctx = createContext<I18n | null>(null);

function initialLocale(): Locale {
  if (typeof window === "undefined") return "en";
  const saved = localStorage.getItem(LOCALE_KEY);
  if (saved === "en" || saved === "fr") return saved;
  return navigator.language.toLowerCase().startsWith("fr") ? "fr" : "en";
}

/** The language of the portal, saved on the device; `page` names the page for the browser tab title. */
export function LocaleProvider({ children, page = "claim" }: { children: ReactNode; page?: "home" | "claim" | "track" }) {
  const [locale, setLocaleState] = useState<Locale>(initialLocale);

  useEffect(() => {
    document.documentElement.lang = locale;
    const d = DICTS[locale];
    document.title = page === "track" ? d.trackTitle : page === "home" ? d.homeTitle : d.pageTitle;
  }, [locale, page]);

  const setLocale = useCallback((l: Locale) => {
    localStorage.setItem(LOCALE_KEY, l);
    setLocaleState(l);
  }, []);

  const value = useMemo<I18n>(() => {
    const t = DICTS[locale];
    const tag = locale === "fr" ? "fr-FR" : "en-GB";
    const asDate = (iso: string) => {
      const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
      return new Date(y, m - 1, d);
    };
    const day = (iso: string) => asDate(iso).toLocaleDateString(tag, { day: "numeric", month: "short", year: "numeric" });
    const longDay = (iso: string) =>
      asDate(iso).toLocaleDateString(tag, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    const money = (amount: number, currency?: string | null) =>
      new Intl.NumberFormat(tag, { style: "currency", currency: currency || "EUR", maximumFractionDigits: amount % 1 ? 2 : 0 }).format(amount);
    const dateTime = (iso: string) => {
      const d = new Date(iso);
      const date = d.toLocaleDateString(tag, { day: "numeric", month: "short", year: "numeric" });
      const time = d.toLocaleTimeString(tag, { hour: "2-digit", minute: "2-digit" });
      return `${date}, ${time}`;
    };
    const note = (check: FileCheck) => {
      const n = t.notes;
      if (check.amount_eur != null && (check.code === "doc_read" || check.code === "doc_fields_missing" || check.note.startsWith("Read:"))) {
        const missing = (check.missing_fields ?? []).map((f) => n.fields[f] ?? f);
        return n.read(money(check.amount_eur, check.currency), check.document_date ? day(check.document_date) : null, missing);
      }
      const byCode = check.code ? (n as unknown as Record<string, unknown>)[check.code] : undefined;
      if (typeof byCode === "string") return byCode;
      const known: [string, string][] = [
        ["Voice statement", n.voice], ["This file type", n.unsupported], ["This PDF is password", n.pdfLocked],
        ["We could not open this PDF", n.pdfOpen], ["This document is empty", n.empty], ["Looks good", n.looks_good],
      ];
      return known.find(([prefix]) => check.note.startsWith(prefix))?.[1] ?? check.note;
    };
    return { locale, setLocale, t, day, longDay, money, dateTime, note };
  }, [locale, setLocale]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useI18n(): I18n {
  const value = useContext(Ctx);
  if (!value) throw new Error("useI18n outside LocaleProvider");
  return value;
}
