/**
 * Client HTTP centralisé du frontend VeriClaim.
 *
 * - Préfixe /api (relatif uniquement — jamais localhost ni :8000 dans le code,
 *   le proxy Vite transfère vers le backend FastAPI).
 * - Ajoute l'en-tête Authorization: Bearer <token> depuis localStorage.
 * - Sur 401 : purge du jeton et redirection vers /login.
 * - Erreurs normalisées via ApiError (status, message, details).
 */
import type {
  AuditListResponse,
  AuditQuery,
  ClaimDetail,
  ClaimListQuery,
  ClaimListResponse,
  ClaimOut,
  ClausesResponse,
  CreateClaimResponse,
  EvaluationResult,
  HealthResponse,
  LoginResponse,
  ProcessResult,
  ReviewAction,
  ReviewQueueResponse,
  Stats,
  User,
} from './types';

export const TOKEN_KEY = 'vericlaim_token';
export const USER_KEY = 'vericlaim_user';

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

// ---------------------------------------------------------------- erreurs
export class ApiError extends Error {
  status: number;
  details?: unknown;
  /** Code d'erreur du pipeline (ex. schema_violation) si présent */
  code?: string;

  constructor(status: number, message: string, details?: unknown, code?: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.details = details;
    this.code = code;
  }
}

function extractError(status: number, raw: string): ApiError {
  try {
    const data = JSON.parse(raw) as Record<string, unknown>;
    if (typeof data.detail === 'string') {
      return new ApiError(status, data.detail);
    }
    if (typeof data.detail === 'object' && data.detail !== null) {
      // Erreur de validation FastAPI
      const details = data.detail as Array<{ msg?: string; loc?: Array<string | number> }>;
      const msg = details
        .map((d) => `${(d.loc ?? []).slice(1).join('.') || 'champ'} : ${d.msg ?? 'invalide'}`)
        .join(' ; ');
      return new ApiError(status, msg || 'Requête invalide', details);
    }
    if (typeof data.message === 'string') {
      return new ApiError(
        status,
        data.message,
        data.details,
        typeof data.error === 'string' ? data.error : undefined,
      );
    }
    if (typeof data.error === 'string') {
      return new ApiError(status, data.error, data.details, data.error);
    }
    return new ApiError(status, raw || `Erreur HTTP ${status}`);
  } catch {
    return new ApiError(status, raw || `Erreur HTTP ${status}`);
  }
}

// ---------------------------------------------------------------- coeur
export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string> | undefined),
  };
  const token = getToken();
  if (token) headers['Authorization'] = `Bearer ${token}`;
  if (options.body && !(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }

  let response: Response;
  try {
    response = await fetch(`/api${path}`, { ...options, headers });
  } catch {
    throw new ApiError(0, 'Backend injoignable. Vérifiez que le serveur API est démarré.');
  }

  if (response.status === 401) {
    clearToken();
    // Synchronise le AuthProvider puis bascule sur l'écran de connexion.
    window.dispatchEvent(new CustomEvent('vericlaim:logout'));
    if (!window.location.pathname.startsWith('/login')) {
      window.location.assign('/login');
    }
    throw new ApiError(401, 'Session expirée ou invalide, veuillez vous reconnecter.');
  }

  const raw = await response.text();
  if (!response.ok) {
    throw extractError(response.status, raw);
  }
  if (!raw) return undefined as T;
  return JSON.parse(raw) as T;
}

/** Récupère une ressource binaire authentifiée (pièces du dossier). */
export async function apiBlob(path: string): Promise<Blob> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const response = await fetch(`/api${path}`, { headers });
  if (!response.ok) {
    const raw = await response.text();
    throw extractError(response.status, raw);
  }
  return response.blob();
}

// ------------------------------------------------------------------ API
export const api = {
  // ----- auth
  async login(username: string, password: string): Promise<LoginResponse> {
    const data = await apiFetch<LoginResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    });
    setToken(data.access_token);
    localStorage.setItem(USER_KEY, JSON.stringify(data.user));
    return data;
  },
  getMe(): Promise<User> {
    return apiFetch<User>('/auth/me');
  },

  // ----- santé & stats
  getHealth(): Promise<HealthResponse> {
    return apiFetch<HealthResponse>('/health');
  },
  getStats(): Promise<Stats> {
    return apiFetch<Stats>('/stats');
  },

  // ----- dossiers
  listClaims(query: ClaimListQuery = {}): Promise<ClaimListResponse> {
    const params = new URLSearchParams();
    if (query.status) params.set('status_filter', query.status);
    if (query.decision) params.set('decision', query.decision);
    if (query.q) params.set('q', query.q);
    if (query.page) params.set('page', String(query.page));
    if (query.page_size) params.set('page_size', String(query.page_size));
    const qs = params.toString();
    return apiFetch<ClaimListResponse>(`/claims${qs ? `?${qs}` : ''}`);
  },
  getClaim(claimId: string): Promise<ClaimDetail> {
    return apiFetch<ClaimDetail>(
      `/claims/${encodeURIComponent(claimId)}`,
    );
  },
  createClaim(formFile: File, attachments: File[]): Promise<CreateClaimResponse> {
    const fd = new FormData();
    fd.append('form_file', formFile, formFile.name);
    for (const file of attachments) {
      fd.append('attachments', file, file.name);
    }
    return apiFetch<CreateClaimResponse>('/claims', {
      method: 'POST',
      body: fd,
    });
  },
  createDemoClaim(): Promise<CreateClaimResponse> {
    const fd = new FormData();
    return apiFetch<CreateClaimResponse>('/claims/demo', {
      method: 'POST',
      body: fd,
    });
  },
  processClaim(claimId: string): Promise<CreateClaimResponse> {
    return apiFetch<CreateClaimResponse>(
      `/claims/${encodeURIComponent(claimId)}/process`,
      { method: 'POST' },
    );
  },

  // ----- revue humaine
  getReviewQueue(): Promise<ReviewQueueResponse> {
    return apiFetch<ReviewQueueResponse>('/review/queue');
  },
  submitReview(
    claimId: string,
    action: ReviewAction,
    comment: string,
  ): Promise<ClaimOut> {
    return apiFetch<ClaimOut>(`/claims/${encodeURIComponent(claimId)}/review`, {
      method: 'POST',
      body: JSON.stringify({ action, comment }),
    });
  },

  // ----- audit & clauses
  listAudit(query: AuditQuery = {}): Promise<AuditListResponse> {
    const params = new URLSearchParams();
    if (query.claim_id) params.set('claim_id', query.claim_id);
    if (query.level) params.set('level', query.level);
    params.set('limit', String(query.limit ?? 200));
    return apiFetch<AuditListResponse>(`/audit?${params.toString()}`);
  },
  listClauses(): Promise<ClausesResponse> {
    return apiFetch<ClausesResponse>('/clauses');
  },

  // ----- évaluation
  getEvaluation(): Promise<EvaluationResult> {
    return apiFetch<EvaluationResult>('/evaluation');
  },
  runEvaluation(): Promise<EvaluationResult> {
    return apiFetch<EvaluationResult>('/evaluation/run', { method: 'POST' });
  },

  // ----- pièces (binaire authentifié → blob)
  async documentObjectUrl(claimId: string, docId: string): Promise<string> {
    const blob = await apiBlob(
      `/claims/${encodeURIComponent(claimId)}/documents/${encodeURIComponent(docId)}/file`,
    );
    return URL.createObjectURL(blob);
  },
};
