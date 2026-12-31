import test from "node:test";
import assert from "node:assert/strict";
import {
  CANONICAL_ORIGIN,
  canonicalUrl,
  handleRequest,
  hostDisposition,
  isApiPath,
} from "../../seo-host.mjs";

const ISSUE_IDS = new Set(["2026-12-25-the-fifty-thousand-wick-printed"]);
const CASE_IDS = new Set(["1972-sees-candies"]);

function ctx(vercelEnv) {
  return {
    ISSUE_IDS,
    CASE_IDS,
    vercelEnv,
    next: (init) => ({ kind: "next", init }),
    rewrite: (dest, init) => ({ kind: "rewrite", dest: String(dest), init }),
  };
}

function request(url, host) {
  return new Request(url, { headers: { host } });
}

test("canonical host passes through", () => {
  assert.deepEqual(hostDisposition("www.paramariboletter.com", "production"), { action: "pass" });
});

test("apex host redirects", () => {
  assert.deepEqual(hostDisposition("paramariboletter.com", "production"), { action: "redirect" });
});

test("production vercel.app aliases redirect", () => {
  assert.deepEqual(hostDisposition("paramaribo-letter.vercel.app", "production"), { action: "redirect" });
  assert.deepEqual(hostDisposition("paramaribo-letter-newsletter.vercel.app", ""), { action: "redirect" });
});

test("unique production vercel.app deployment redirects when VERCEL_ENV=production", () => {
  assert.deepEqual(
    hostDisposition("paramaribo-letter-abc123xyz.vercel.app", "production"),
    { action: "redirect" },
  );
});

test("preview vercel.app hosts are noindex, not redirected", () => {
  assert.deepEqual(
    hostDisposition("paramaribo-letter-git-cursor-fix-seo-team.vercel.app", "preview"),
    { action: "noindex" },
  );
  assert.deepEqual(
    hostDisposition("paramaribo-letter-git-cursor-fix-seo-team.vercel.app", ""),
    { action: "noindex" },
  );
});

test("redirect preserves path and query", () => {
  assert.equal(
    canonicalUrl("/issue", "?id=2026-12-25-the-fifty-thousand-wick-printed"),
    `${CANONICAL_ORIGIN}/issue?id=2026-12-25-the-fifty-thousand-wick-printed`,
  );
});

test("production vercel.app homepage 308s to the canonical host", () => {
  const response = handleRequest(
    request("https://paramaribo-letter.vercel.app/issue?id=2026-12-25-the-fifty-thousand-wick-printed", "paramaribo-letter.vercel.app"),
    ctx("production"),
  );
  assert.equal(response.status, 308);
  assert.equal(
    response.headers.get("location"),
    `${CANONICAL_ORIGIN}/issue?id=2026-12-25-the-fifty-thousand-wick-printed`,
  );
});

test("preview issue rewrite stays on the preview host and sets noindex", () => {
  const result = handleRequest(
    request(
      "https://paramaribo-letter-git-seo-team.vercel.app/issue?id=2026-12-25-the-fifty-thousand-wick-printed",
      "paramaribo-letter-git-seo-team.vercel.app",
    ),
    ctx("preview"),
  );
  assert.equal(result.kind, "rewrite");
  assert.match(result.dest, /\/issue-pages\/2026-12-25-the-fifty-thousand-wick-printed$/);
  assert.equal(result.init.headers["x-robots-tag"], "noindex, nofollow");
});

test("unknown issue ids return 404 instead of the empty shell", async () => {
  const response = handleRequest(
    request("https://www.paramariboletter.com/issue?id=does-not-exist", "www.paramariboletter.com"),
    ctx("production"),
  );
  assert.equal(response.status, 404);
  assert.equal(response.headers.get("x-robots-tag"), "noindex, nofollow");
  const body = await response.text();
  assert.match(body, /noindex/);
});

test("production alias API POST is not redirected", () => {
  assert.equal(isApiPath("/api/notify"), true);
  assert.equal(isApiPath("/agents"), false);
  const result = handleRequest(
    new Request("https://paramaribo-letter.vercel.app/api/notify", {
      method: "POST",
      headers: { host: "paramaribo-letter.vercel.app", "content-type": "application/json" },
      body: "{}",
    }),
    ctx("production"),
  );
  assert.equal(result.kind, "next");
  assert.equal(result.init, undefined);
});

test("canonical issue rewrite does not add noindex", () => {
  const result = handleRequest(
    request(
      "https://www.paramariboletter.com/issue?id=2026-12-25-the-fifty-thousand-wick-printed",
      "www.paramariboletter.com",
    ),
    ctx("production"),
  );
  assert.equal(result.kind, "rewrite");
  assert.equal(result.init, undefined);
});
