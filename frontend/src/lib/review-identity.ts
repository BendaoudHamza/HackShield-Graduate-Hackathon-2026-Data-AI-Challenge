/**
 * Reviewer identity used by the server-side review proxy. Read on the server
 * only (route handlers); the browser learns it from GET /api/review/identity.
 * Agreed with the core team for the demo: "reviewer-demo".
 */
export const REVIEWER_ID = process.env.REVIEWER_ID ?? "reviewer-demo";
