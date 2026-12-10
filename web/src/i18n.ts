// Client portal wording, French (default for clients) and English. The handler and audit views
// stay in English. Texts that come from the API (result card, letter) use ?lang= on the API.

export type Lang = 'fr' | 'en';

export function loadLang(): Lang {
  try {
    const v = window.localStorage.getItem('vc.lang');
    return v === 'en' ? 'en' : 'fr';
  } catch {
    return 'fr';
  }
}

export function saveLang(lang: Lang): void {
  try {
    window.localStorage.setItem('vc.lang', lang);
  } catch {
    /* storage unavailable: the choice lasts for this page only */
  }
}

const en = {
  demoData: 'Demo data',
  processedLocally: 'Your files are processed locally in this prototype. Demo data only.',
  fileClaim: 'File a claim',
  myClaim: 'My claim',
  lead: 'Tell us what happened to your car. It takes about three minutes. You can go back to any step before you send your claim.',
  steps: ['What happened', 'Photos', 'Repair quote', 'Review and submit'],
  stepOf: (i: number, n: number, label: string) => `Step ${i} of ${n}: ${label}`,
  prefilled: 'The form is prefilled with demo data. You can change any field.',
  policy: 'Policy number',
  policyHelp: (product: string, from: string, to: string) => `${product}, cover from ${from} to ${to}`,
  policyChooseHelp: 'Choose one of the demo policies',
  policyChoose: 'Choose a policy',
  demoSuffix: '(demo data)',
  date: 'Date of the incident',
  datePlaceholder: 'dd/mm/yyyy',
  dateHelp: 'Format: day/month/year',
  type: 'What happened',
  typeChoose: 'Choose what happened',
  types: { collision: 'Collision', glass: 'Broken glass', theft: 'Theft', mechanical_failure: 'Mechanical failure' } as Record<string, string>,
  description: 'Describe what happened',
  descriptionHelp: 'Where it happened, which parts of the car are damaged.',
  demoDescription: 'Another car hit me at a traffic light. One panel at the back is dented.',
  amount: 'Amount you are claiming (EUR)',
  amountHelp: 'Usually the total of your repair quote.',
  errPolicy: 'Choose your policy number.',
  errDate: 'Enter the date of the incident.',
  errFuture: 'The date cannot be in the future.',
  errType: 'Choose what happened.',
  errDescription: 'Describe what happened in a few words.',
  errDescriptionLong: 'Use 2000 characters or fewer.',
  errAmount: 'Enter the amount you are claiming, in euros.',
  errAmountMax: 'Enter an amount up to 1 000 000 EUR.',
  errType_: (name: string, kind: string, allowed: string) => `${name}: ${kind} must be ${allowed}.`,
  errBig: (name: string) => `${name} is larger than 10 MB.`,
  errEmpty: (name: string) => `${name} is empty.`,
  kindPhotos: 'photos',
  kindQuote: 'the repair quote',
  maxPhotos: (n: number) => `You can add up to ${n} photos.`,
  maxFiles: (n: number) => `You can send up to ${n} files.`,
  photosHelp: (n: number) => `Add up to ${n} photos of the damage (JPG or PNG, 10 MB each). Photos from close up and from a few steps away help us most.`,
  photosDrop: 'Drag photos here or click to choose files',
  addDemoPhoto: 'Add the demo photo',
  loadingDemoPhoto: 'Loading the demo photo',
  demoPhotoMissing: 'Demo photo not available',
  demoPhotoMissingText: 'The demo photo is not available on this computer. You can add your own JPG or PNG photo instead.',
  photoNotAdded: 'Photo not added',
  noPhoto: 'No photo yet. You can still continue: we will ask for photos later if we need them.',
  remove: (name: string) => `Remove ${name}`,
  preview: (name: string) => `Preview of ${name}`,
  previews: 'Photo previews',
  quoteHelp: 'Add the repair quote from your garage (PDF or text file, 10 MB at most).',
  quoteDrop: 'Drag the repair quote here or click to choose a file',
  demoQuote: 'Use a demo repair quote',
  quoteNotAdded: 'Quote not added',
  reviewHelp: 'Check your answers, then send your claim.',
  answers: 'Your answers',
  description_: 'Description',
  amountClaimed: 'Amount claimed',
  photos: 'Photos',
  quote: 'Repair quote',
  none: 'None',
  sendError: 'We could not send your claim',
  back: 'Back',
  next: 'Next',
  send: 'Send my claim',
  sending: 'Sending and checking your claim...',
  loadDemo: 'Load a demo claim',
  loadDemoHelp: 'See what a policyholder sees for claims that were already sent.',
  claimNo: (ref: string) => `Claim no. ${ref}`,
  otherDemo: 'Other demo claims',
  newClaim: 'File a new claim',
  noClaim: 'You have not sent a claim in this demo yet. File one, or open a demo claim.',
  reference: 'Claim reference',
  on: (kind: string, date: string) => `${kind} on ${date}`,
  claimed: (amount: string) => `claimed ${amount}`,
  loadingClaim: 'Loading your claim...',
  loadError: 'We could not load this claim',
  status: { covered: 'Covered', not_covered: 'Not covered', additional_check: 'Being reviewed', documents_requested: 'Documents needed' } as Record<string, string>,
  amountWePay: 'Amount we pay',
  clauseApplies: 'The part of your policy that applies:',
  clausesApply: 'The parts of your policy that apply:',
  aiPhoto: 'Photo analysis assisted by AI. A claims handler can always review it.',
  aiLetter: 'Text rephrased by AI from the checked facts of your claim.',
  aiLetterShort: 'Rephrased by AI',
  reviewedByPerson: 'A member of our claims team reviewed this claim.',
  documentsHelp: 'Documents that would help',
  nextSteps: 'What happens next',
  letterPreview: 'Preview of your letter (draft)',
  letter: 'Draft letter',
  progress: 'Claim progress',
  states: { complete: 'done', current: 'in progress', incomplete: 'not started' } as Record<string, string>,
  language: 'Language',
};

export type ClientTexts = typeof en;

const fr: ClientTexts = {
  demoData: 'Données de démo',
  processedLocally: 'Vos fichiers sont traités localement dans ce prototype. Données de démonstration uniquement.',
  fileClaim: 'Déclarer un sinistre',
  myClaim: 'Mon dossier',
  lead: "Dites-nous ce qui est arrivé à votre voiture. Cela prend environ trois minutes. Vous pouvez revenir à chaque étape avant d'envoyer votre déclaration.",
  steps: ["Ce qui s'est passé", 'Photos', 'Devis de réparation', 'Vérifier et envoyer'],
  stepOf: (i, n, label) => `Étape ${i} sur ${n} : ${label}`,
  prefilled: 'Le formulaire est prérempli avec des données de démo. Vous pouvez modifier chaque champ.',
  policy: 'Numéro de contrat',
  policyHelp: (product, from, to) => `${product}, garanti du ${from} au ${to}`,
  policyChooseHelp: 'Choisissez un des contrats de démo',
  policyChoose: 'Choisissez un contrat',
  demoSuffix: '(données de démo)',
  date: 'Date du sinistre',
  datePlaceholder: 'jj/mm/aaaa',
  dateHelp: 'Format : jour/mois/année',
  type: 'Type de sinistre',
  typeChoose: 'Choisissez le type de sinistre',
  types: { collision: 'Collision', glass: 'Bris de glace', theft: 'Vol', mechanical_failure: 'Panne mécanique' },
  description: "Décrivez ce qui s'est passé",
  descriptionHelp: 'Où cela s’est produit, quelles parties de la voiture sont endommagées.',
  demoDescription: "Une voiture m'a percuté à un feu rouge. Un panneau à l'arrière est enfoncé.",
  amount: 'Montant demandé (EUR)',
  amountHelp: 'En général, le total de votre devis de réparation.',
  errPolicy: 'Choisissez votre numéro de contrat.',
  errDate: 'Indiquez la date du sinistre.',
  errFuture: 'La date ne peut pas être dans le futur.',
  errType: 'Choisissez le type de sinistre.',
  errDescription: "Décrivez en quelques mots ce qui s'est passé.",
  errDescriptionLong: 'Utilisez 2000 caractères au maximum.',
  errAmount: 'Indiquez le montant demandé, en euros.',
  errAmountMax: "Indiquez un montant jusqu'à 1 000 000 EUR.",
  errType_: (name, kind, allowed) => `${name} : ${kind} doivent être au format ${allowed}.`,
  errBig: (name) => `${name} dépasse 10 Mo.`,
  errEmpty: (name) => `${name} est vide.`,
  kindPhotos: 'les photos',
  kindQuote: 'le devis',
  maxPhotos: (n) => `Vous pouvez ajouter jusqu'à ${n} photos.`,
  maxFiles: (n) => `Vous pouvez envoyer jusqu'à ${n} fichiers.`,
  photosHelp: (n) => `Ajoutez jusqu'à ${n} photos des dommages (JPG ou PNG, 10 Mo chacune). Des photos de près et avec un peu de recul nous aident le plus.`,
  photosDrop: 'Glissez vos photos ici ou cliquez pour choisir des fichiers',
  addDemoPhoto: 'Ajouter la photo de démo',
  loadingDemoPhoto: 'Chargement de la photo de démo',
  demoPhotoMissing: 'Photo de démo indisponible',
  demoPhotoMissingText: "La photo de démo n'est pas disponible sur cet ordinateur. Vous pouvez ajouter votre propre photo JPG ou PNG.",
  photoNotAdded: 'Photo non ajoutée',
  noPhoto: "Pas encore de photo. Vous pouvez continuer : nous vous en demanderons plus tard si besoin.",
  remove: (name) => `Retirer ${name}`,
  preview: (name) => `Aperçu de ${name}`,
  previews: 'Aperçus des photos',
  quoteHelp: 'Ajoutez le devis de réparation de votre garage (PDF ou fichier texte, 10 Mo maximum).',
  quoteDrop: 'Glissez le devis ici ou cliquez pour choisir un fichier',
  demoQuote: 'Utiliser un devis de démo',
  quoteNotAdded: 'Devis non ajouté',
  reviewHelp: 'Vérifiez vos réponses, puis envoyez votre déclaration.',
  answers: 'Vos réponses',
  description_: 'Description',
  amountClaimed: 'Montant demandé',
  photos: 'Photos',
  quote: 'Devis de réparation',
  none: 'Aucun',
  sendError: "Nous n'avons pas pu envoyer votre déclaration",
  back: 'Retour',
  next: 'Suivant',
  send: 'Envoyer ma déclaration',
  sending: 'Envoi et vérification de votre déclaration...',
  loadDemo: 'Charger un dossier de démo',
  loadDemoHelp: 'Voyez ce que voit un assuré pour des dossiers déjà envoyés.',
  claimNo: (ref) => `Dossier n° ${ref}`,
  otherDemo: 'Autres dossiers de démo',
  newClaim: 'Nouvelle déclaration',
  noClaim: "Vous n'avez pas encore envoyé de déclaration dans cette démo. Déclarez un sinistre ou ouvrez un dossier de démo.",
  reference: 'Référence du dossier',
  on: (kind, date) => `${kind} le ${date}`,
  claimed: (amount) => `montant demandé ${amount}`,
  loadingClaim: 'Chargement de votre dossier...',
  loadError: "Nous n'avons pas pu charger ce dossier",
  status: { covered: 'Couvert', not_covered: 'Non couvert', additional_check: "En cours d'examen", documents_requested: 'Documents demandés' },
  amountWePay: 'Montant versé',
  clauseApplies: 'Clause de votre contrat qui s’applique :',
  clausesApply: 'Clauses de votre contrat qui s’appliquent :',
  aiPhoto: 'Analyse de la photo assistée par IA. Un gestionnaire peut toujours la revoir.',
  aiLetter: 'Texte reformulé par IA à partir des éléments vérifiés de votre dossier',
  aiLetterShort: 'Reformulé par IA',
  reviewedByPerson: 'Un membre de notre équipe sinistres a examiné ce dossier.',
  documentsHelp: 'Documents utiles',
  nextSteps: 'Prochaines étapes',
  letterPreview: 'Aperçu de votre courrier (projet)',
  letter: 'Projet de courrier',
  progress: 'Avancement du dossier',
  states: { complete: 'terminé', current: 'en cours', incomplete: 'pas commencé' },
  language: 'Langue',
};

export const CLIENT_TEXTS: Record<Lang, ClientTexts> = { en, fr };

// App shell (header, space switcher, footer): follows the language toggle in every space.
export type Space = 'client' | 'handler' | 'audit';

const shellEn = {
  spaces: {
    client: { name: 'Client space', description: 'File and follow a claim' },
    handler: { name: 'Claims handler', description: 'Work through pending claims' },
    audit: { name: 'Technical audit', description: 'Metrics, traceability and evaluation' },
  } as Record<Space, { name: string; description: string }>,
  switchSpace: 'Choose a space',
  openSpaces: (current: string) => `Space: ${current}. Choose another space`,
  noSignIn: 'Demo — no sign-in',
  skip: 'Skip to main content',
  englishOnly: 'This space is in English.',
  language: 'Language',
  event: 'HackShield Graduate Hackathon 2026',
  footer: 'Prototype built for the HackShield Graduate Hackathon 2026. Demo data only.',
  partners: 'Event partners',
  pageTitles: { client: 'Client space', handler: 'Claims handler', audit: 'Technical audit' } as Record<Space, string>,
};

export type ShellTexts = typeof shellEn;

const shellFr: ShellTexts = {
  spaces: {
    client: { name: 'Espace client', description: 'Déclarer et suivre un sinistre' },
    handler: { name: 'Espace gestionnaire', description: 'Traiter les dossiers en attente' },
    audit: { name: 'Audit technique', description: 'Mesures, traçabilité et évaluation' },
  },
  switchSpace: 'Choisir un espace',
  openSpaces: (current) => `Espace : ${current}. Choisir un autre espace`,
  noSignIn: 'Démo — sans authentification',
  skip: 'Aller au contenu principal',
  englishOnly: 'Cet espace est en anglais.',
  language: 'Langue',
  event: 'HackShield Graduate Hackathon 2026',
  footer: 'Prototype réalisé pour le HackShield Graduate Hackathon 2026. Données de démonstration uniquement.',
  partners: "Partenaires de l'événement",
  pageTitles: { client: 'Espace client', handler: 'Espace gestionnaire', audit: 'Audit technique' },
};

export const SHELL_TEXTS: Record<Lang, ShellTexts> = { en: shellEn, fr: shellFr };

export function eurLang(value: number | null | undefined, lang: Lang): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '-';
  const [int, dec] = Math.abs(value).toFixed(2).split('.');
  const sign = value < 0 ? '-' : '';
  return `${sign}${int.replace(/\B(?=(\d{3})+(?!\d))/g, ' ')}${lang === 'fr' ? ',' : '.'}${dec} EUR`;
}

export function dateLang(iso: string | null | undefined, lang: Lang): string {
  if (!iso) return '-';
  const d = new Date(iso.length === 10 ? iso + 'T00:00:00' : iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(lang === 'fr' ? 'fr-FR' : 'en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}
