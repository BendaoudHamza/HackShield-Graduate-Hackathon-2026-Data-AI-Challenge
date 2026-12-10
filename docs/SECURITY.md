# Sécurité

| Mesure | Implémentation |
|---|---|
| HTTPS | `scripts/serve.py` : uvicorn TLS sur :8443, certificat ECDSA P-256 auto-signé (`scripts/generate_cert.py`, SAN localhost + IP LAN). Serveur :8080 qui redirige en 308 vers HTTPS. |
| HSTS | `Strict-Transport-Security: max-age=31536000; includeSubDomains` sur les réponses HTTPS. |
| CAPTCHA | Auto-hébergé (`web/captcha.py`), sans service tiers, fonctionne hors ligne. Image PNG déformée ; le client ne reçoit qu'un jeton `HMAC(secret, nonce|expiration|sha256(réponse))`. Validité 5 min, usage unique. Exigé pour déposer un dossier. |
| Limitation de débit | Par IP et par route : 6 dossiers/min, 20 classifications/min, 30 captchas/min (HTTP 429). |
| Uploads | Liste blanche d'extensions, vérification des octets magiques (PDF/PNG/JPEG), 15 Mo/fichier, 60 Mo/requête, noms de fichiers générés côté serveur, stockage dans `var/` (ignoré par git). |
| En-têtes | CSP sans script inline (`script-src 'self'`), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer`, COOP, `Cache-Control: no-store` sur l'API. Docs OpenAPI désactivées. |
| XSS | Toute donnée affichée est échappée côté client. |
| Portail de revue | Jeton `VERICLAIM_REVIEWER_TOKEN` (.env), comparaison en temps constant. Les décisions humaines sont ajoutées, la sortie machine n'est jamais écrasée. |
| Secrets | Aucun secret dans le dépôt ; `.env` ignoré ; jetons temporaires générés si absents. |

## Limites (à dire au jury)

- Le certificat auto-signé déclenche un avertissement navigateur. En production : certificat d'une AC (Let's Encrypt) derrière un reverse proxy.
- Un CAPTCHA texte peut être cassé par OCR ; c'est un ralentisseur combiné au rate limiting, pas une garantie. Alternative en ligne : hCaptcha / Turnstile (au prix d'un service externe).
- Le rate limiting est en mémoire (un seul processus). Le jeton reviewer est partagé : pas de comptes individuels ni de journal d'authentification.
- Les uploads ne sont pas chiffrés au repos ni purgés automatiquement.
