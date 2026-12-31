/**
 * Canonical-host and crawl policy for The Paramaribo Letter.
 *
 * Production *.vercel.app hosts 308 to https://www.paramariboletter.com.
 * Preview *.vercel.app hosts stay reachable and send X-Robots-Tag: noindex.
 * Keep this file in sync with middleware.js; render_issue_html.py regenerates
 * the ID lists, not this policy.
 */

export const CANONICAL_ORIGIN = "https://www.paramariboletter.com";
export const CANONICAL_HOST = "www.paramariboletter.com";
export const APEX_HOST = "paramariboletter.com";
export const PRODUCTION_VERCEL_HOSTS = Object.freeze([
  "paramaribo-letter.vercel.app",
  "paramaribo-letter-newsletter.vercel.app",
]);

const NOINDEX = "noindex, nofollow";

export function normalizeHost(hostHeader) {
  return String(hostHeader || "")
    .split(",")[0]
    .trim()
    .split(":")[0]
    .toLowerCase();
}

export function isVercelAppHost(host) {
  return host === "vercel.app" || host.endsWith(".vercel.app");
}

export function canonicalUrl(pathname, search) {
  const path = pathname || "/";
  const query = !search || search === "?" ? "" : search.startsWith("?") ? search : `?${search}`;
  return `${CANONICAL_ORIGIN}${path}${query}`;
}

export function isApiPath(pathname) {
  return pathname === "/api" || String(pathname || "").startsWith("/api/");
}

/**
 * @returns {{ action: "pass" | "redirect" | "noindex" }}
 */
export function hostDisposition(hostHeader, vercelEnv) {
  const host = normalizeHost(hostHeader);
  const env = String(vercelEnv || "").toLowerCase();

  if (!host || host === CANONICAL_HOST || host === "localhost" || host === "127.0.0.1") {
    return { action: "pass" };
  }
  if (host === APEX_HOST) {
    return { action: "redirect" };
  }
  if (!isVercelAppHost(host)) {
    return { action: "pass" };
  }
  // Preview and `vercel dev` must keep working for pull-request review.
  if (env === "preview" || env === "development") {
    return { action: "noindex" };
  }
  if (PRODUCTION_VERCEL_HOSTS.includes(host) || env === "production") {
    return { action: "redirect" };
  }
  // Unknown *.vercel.app with no production signal: treat as a preview host.
  return { action: "noindex" };
}

function extraHeaders(disposition, more) {
  const headers = { ...(more || {}) };
  if (disposition.action === "noindex") {
    headers["x-robots-tag"] = NOINDEX;
  }
  return Object.keys(headers).length ? headers : undefined;
}

function notFoundResponse(disposition) {
  const headers = {
    "content-type": "text/html; charset=utf-8",
    "x-robots-tag": NOINDEX,
  };
  if (disposition.action === "noindex") {
    headers["x-robots-tag"] = NOINDEX;
  }
  const html = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Not found · The Paramaribo Letter</title>
  <meta name="robots" content="noindex" />
  <link rel="canonical" href="${CANONICAL_ORIGIN}/" />
</head>
<body>
  <p>Not found. <a href="/">Back to The Paramaribo Letter</a>.</p>
</body>
</html>
`;
  return new Response(html, { status: 404, headers });
}

export function handleRequest(request, ctx) {
  const { ISSUE_IDS, CASE_IDS, next, rewrite, vercelEnv } = ctx;
  const url = new URL(request.url);
  const host = request.headers.get("host") || url.host;
  const disposition = hostDisposition(host, vercelEnv);

  // urllib and some monitors POST to the production alias. A 308 would drop the
  // body or fail the client, so API routes stay on the requested host.
  if (disposition.action === "redirect" && !isApiPath(url.pathname)) {
    return Response.redirect(canonicalUrl(url.pathname, url.search), 308);
  }

  const previewHeaders = extraHeaders(disposition);

  if (url.pathname === "/issue" || url.pathname === "/case") {
    const id = url.searchParams.get("id") || "";
    const [ids, dir] = url.pathname === "/case" ? [CASE_IDS, "/case-pages/"] : [ISSUE_IDS, "/issue-pages/"];
    if (!ids.has(id)) {
      return notFoundResponse(disposition);
    }
    const dest = new URL(dir + id, request.url);
    dest.search = "";
    return previewHeaders ? rewrite(dest, { headers: previewHeaders }) : rewrite(dest);
  }

  // Rewrite targets stay crawl-blocked; a direct hit should not be indexed.
  if (url.pathname.startsWith("/issue-pages/") || url.pathname.startsWith("/case-pages/")) {
    return next({ headers: extraHeaders(disposition, { "x-robots-tag": NOINDEX }) });
  }

  return previewHeaders ? next({ headers: previewHeaders }) : next();
}
