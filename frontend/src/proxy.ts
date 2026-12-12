import { NextResponse, type NextRequest } from "next/server";

/**
 * Workspace pages (other than /admin, the first screen) are only served to a browser that has signed in, or chosen a
 * role when no login is asked. Otherwise the browser is sent to /admin first, so no workspace page code is downloaded.
 *
 * This only checks that a cookie is there: whether the session is real, and what the role may do, is decided by
 * the API on every request (backend/src/vericlaim/auth.py). A made-up cookie gets past here, then gets 401.
 */
export function proxy(request: NextRequest) {
  // vericlaim_session: signed in with a password; vericlaim_role: a role chosen when no login is asked (for now).
  if (request.cookies.has("vericlaim_session") || request.cookies.has("vericlaim_role")) return NextResponse.next();
  const signIn = new URL("/admin", request.url);
  signIn.searchParams.set("next", request.nextUrl.pathname);
  return NextResponse.redirect(signIn);
}

export const config = {
  matcher: "/admin/:path+",
};
