// Unit tests for worker/intake.mjs. Run: node --test worker/
import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import worker, * as intake from "./intake.mjs";

const { handleIntake, readBody } = intake;
const { SUCCESS_URL, MAX_BODY_BYTES, FIELDS, CATEGORY, AUTHORIZATION, PUBLICATION } = intake.constants;

const ORIGIN = "https://codethor0.github.io";
const VALID = {
  name: "Test Person",
  email: "test@example.org",
  organization: "Example Org",
  question: "Assess agent tool-call authorization boundaries.",
  objective: "Internal hardening",
  scope: "Staging only",
  authorization: "owner",
  timeline: "Q4",
  budget: "To discuss",
  publication: "private",
  notes: "",
  confirm: "yes",
};

function req(fields, { method = "POST", origin = ORIGIN, type = "application/x-www-form-urlencoded" } = {}) {
  const headers = { "Content-Type": type };
  if (origin) headers.Origin = origin;
  return new Request("https://thor-sec.codethor0.workers.dev/api/request", {
    method,
    headers,
    body: method === "POST" ? new URLSearchParams(fields).toString() : undefined,
  });
}

function env({ limit = true } = {}) {
  return {
    INTAKE_GITHUB_TOKEN: "test-token-not-real",
    INTAKE_LIMITER: { limit: async () => ({ success: limit }) },
    ASSETS: { fetch: async () => new Response("asset") },
  };
}

let calls = [];
test.beforeEach(() => {
  calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    return new Response("{}", { status: 201 });
  };
});

test("valid request files one issue and redirects", async () => {
  const res = await handleIntake(req(VALID), env());
  assert.equal(res.status, 303);
  assert.equal(res.headers.get("Location"), SUCCESS_URL);
  assert.equal(calls.length, 1);
  assert.match(calls[0].url, /repos\/codethor0\/thor-sec-intake\/issues$/);
  const issue = JSON.parse(calls[0].init.body);
  assert.ok(issue.title.length <= 120);
  assert.match(issue.body, /Request ID:/);
  assert.doesNotMatch(issue.body, /User-Agent|CF-Connecting-IP|test-token-not-real/i);
});

test("the fenced email address survives a copy exactly, free text stays quiet", async () => {
  const email = "research+team@example.org";
  const res = await handleIntake(req({
    ...VALID, email, question: "Ask @team about #28", notes: "cc @someone about #12",
  }), env());
  assert.equal(res.status, 303);
  assert.equal(calls.length, 1);
  const { title, body } = JSON.parse(calls[0].init.body);
  const field = body.split("### Email\n\n")[1].split("\n### ")[0];
  assert.equal(field, ["```text", email, "```"].join("\n"));
  assert.doesNotMatch(title + body, /@team|#28|@someone|#12/);
});

test("a backtick run inside an email stays within its own Markdown fence", async () => {
  const email = "qa```box@example.org";
  assert.equal((await handleIntake(req({ ...VALID, email }), env())).status, 303);
  const { body } = JSON.parse(calls[0].init.body);
  const field = body.split("### Email\n\n")[1].split("\n### ")[0];
  assert.equal(field, ["````text", email, "````"].join("\n"));
});

test("mentions in submitted text are neutralized", async () => {
  await handleIntake(req({ ...VALID, notes: "cc @someone about #12" }), env());
  const issue = JSON.parse(calls[0].init.body);
  assert.doesNotMatch(issue.body, /@someone|#12/);
});

for (const [label, fields] of [
  ["missing name", { ...VALID, name: "" }],
  ["invalid email", { ...VALID, email: "not-an-email" }],
  ["missing question", { ...VALID, question: "" }],
  ["oversized value", { ...VALID, question: "x".repeat(2501) }],
  ["newline in single-line field", { ...VALID, name: "a\nb" }],
  ["invalid authorization", { ...VALID, authorization: "admin" }],
  ["missing confirmation", { ...VALID, confirm: "" }],
]) {
  test(`rejects ${label}`, async () => {
    const res = await handleIntake(req(fields), env());
    assert.equal(res.status, 400);
    assert.equal(calls.length, 0);
    assert.doesNotMatch(await res.text(), /not-an-email|admin/);
  });
}

test("a filled hidden field is refused openly, never shown as recorded", async () => {
  const res = await handleIntake(req({ ...VALID, website: "https://example.org" }), env());
  assert.equal(res.status, 400);
  assert.equal(res.headers.get("Location"), null);
  assert.match(await res.text(), /not recorded[\s\S]*email /);
  assert.equal(calls.length, 0);
});

test("GET is rejected with 405", async () => {
  const res = await handleIntake(req(null, { method: "GET" }), env());
  assert.equal(res.status, 405);
  assert.equal(res.headers.get("Allow"), "POST");
});

test("untrusted and missing Origin are rejected", async () => {
  assert.equal((await handleIntake(req(VALID, { origin: "https://evil.example" }), env())).status, 403);
  assert.equal((await handleIntake(req(VALID, { origin: null }), env())).status, 403);
  assert.equal(calls.length, 0);
});

test("the null Origin that browsers send from a no-referrer page is rejected", async () => {
  // This is why work.html must keep its strict-origin policy. site_audit.py checks that.
  const res = await handleIntake(req(VALID, { origin: "null" }), env());
  assert.equal(res.status, 403);
  assert.match(await res.text(), /email/i);
  assert.equal(calls.length, 0);
});

test("wrong content type is rejected", async () => {
  assert.equal((await handleIntake(req(VALID, { type: "application/json" }), env())).status, 415);
  assert.equal((await handleIntake(req(VALID, { type: "multipart/form-data; boundary=x" }), env())).status, 415);
});

test("oversized body is rejected", async () => {
  const res = await handleIntake(req({ ...VALID, notes: "x".repeat(MAX_BODY_BYTES) }), env());
  assert.equal(res.status, 413);
  assert.equal(calls.length, 0);
});

test("rate limit returns 429", async () => {
  assert.equal((await handleIntake(req(VALID), env({ limit: false }))).status, 429);
  assert.equal(calls.length, 0);
});

test("missing secret fails closed", async () => {
  const e = env();
  delete e.INTAKE_GITHUB_TOKEN;
  assert.equal((await handleIntake(req(VALID), e)).status, 503);
});

test("GitHub failure returns generic 503", async () => {
  globalThis.fetch = async () => new Response("secret internals", { status: 500 });
  const res = await handleIntake(req(VALID), env());
  assert.equal(res.status, 503);
  assert.doesNotMatch(await res.text(), /secret internals/);
});

test("responses carry security headers", async () => {
  const res = await handleIntake(req(null, { method: "GET" }), env());
  for (const h of ["Content-Security-Policy", "X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy", "X-Robots-Tag"]) {
    assert.ok(res.headers.get(h), h);
  }
  assert.equal(res.headers.get("Cache-Control"), "no-store");
});

test("other paths are served from static assets", async () => {
  const res = await worker.fetch(new Request("https://thor-sec.codethor0.workers.dev/work.html"), env());
  assert.equal(await res.text(), "asset");
});

// A request whose body arrives as a stream with no Content-Length header.
function streamReq(chunks, headers = {}) {
  let pulled = 0;
  const body = new ReadableStream({
    pull(controller) {
      if (pulled < chunks.length) controller.enqueue(chunks[pulled++]);
      else controller.close();
    },
  });
  const request = {
    method: "POST",
    headers: new Headers({ Origin: ORIGIN, "Content-Type": "application/x-www-form-urlencoded", ...headers }),
    body,
  };
  return { request, pulled: () => pulled };
}

const enc = new TextEncoder();
const VALID_BYTES = enc.encode(new URLSearchParams(VALID).toString());

test("missing limiter binding fails closed", async () => {
  const e = env();
  delete e.INTAKE_LIMITER;
  const res = await handleIntake(req(VALID), e);
  assert.equal(res.status, 503);
  assert.equal(calls.length, 0);
});

test("limiter error fails closed", async () => {
  const e = env();
  e.INTAKE_LIMITER = { limit: async () => { throw new Error("limiter down"); } };
  const res = await handleIntake(req(VALID), e);
  assert.equal(res.status, 503);
  assert.doesNotMatch(await res.text(), /limiter down/);
  assert.equal(calls.length, 0);
});

test("oversized streamed body without Content-Length is rejected early", async () => {
  const chunk = new Uint8Array(4096).fill(0x61);
  const { request, pulled } = streamReq(Array.from({ length: 64 }, () => chunk));
  const res = await handleIntake(request, env());
  assert.equal(res.status, 413);
  assert.equal(calls.length, 0);
  assert.ok(pulled() < 64, "stream was cancelled before it was fully read");
});

test("misleading Content-Length does not bypass the limit", async () => {
  const chunk = new Uint8Array(8192).fill(0x61);
  const { request } = streamReq([chunk, chunk, chunk, chunk], { "Content-Length": "10" });
  const res = await handleIntake(request, env());
  assert.equal(res.status, 413);
  assert.equal(calls.length, 0);
});

test("valid body streamed in one-byte chunks is accepted", async () => {
  const { request } = streamReq(Array.from(VALID_BYTES, (b) => Uint8Array.of(b)));
  const res = await handleIntake(request, env());
  assert.equal(res.status, 303);
  assert.equal(calls.length, 1);
});

test("multibyte UTF-8 split across chunks is decoded intact", async () => {
  const question = "Pr\u00fcfung \u6e2c\u8a66 \u2603 authorization boundary";
  const bytes = enc.encode(new URLSearchParams({ ...VALID, question }).toString());
  const { request } = streamReq(Array.from(bytes, (b) => Uint8Array.of(b)));
  const res = await handleIntake(request, env());
  assert.equal(res.status, 303);
  assert.match(JSON.parse(calls[0].init.body).body, /Pr\u00fcfung \u6e2c\u8a66 \u2603/);
});

test("body at exactly the limit is read; one byte more is rejected", async () => {
  const exact = new Uint8Array(MAX_BODY_BYTES).fill(0x61);
  assert.equal((await readBody(streamReq([exact]).request)).length, MAX_BODY_BYTES);
  assert.equal(await readBody(streamReq([exact, Uint8Array.of(0x61)]).request), null);
});

test("empty body is treated as empty input", async () => {
  assert.equal(await readBody({ body: null }), "");
});

// ---- request categories

for (const [category, label, prefix] of [
  ["commission", "Commissioned research or review", "Research request"],
  ["sponsorship", "Sponsorship, grant or other funding", "Sponsorship inquiry"],
  ["collaboration", "Academic or open-source collaboration", "Collaboration inquiry"],
  ["other", "Media or general question", "General inquiry"],
]) {
  test(`category ${category} is recorded and leads the private title`, async () => {
    const res = await handleIntake(req({ ...VALID, category }), env());
    assert.equal(res.status, 303);
    const issue = JSON.parse(calls[0].init.body);
    assert.ok(issue.title.startsWith(`${prefix}: Example Org - `), issue.title);
    assert.ok(issue.body.includes(`### Request type\n\n\`\`\`text\n${label}\n`), issue.body);
  });
}

test("a form without a category is filed as a research request", async () => {
  const res = await handleIntake(req(VALID), env());
  assert.equal(res.status, 303);
  assert.match(JSON.parse(calls[0].init.body).title, /^Research request: /);
});

test("unknown categories are rejected without filing or echoing", async () => {
  for (const category of ["admin", "__proto__", "constructor", "Sponsorship"]) {
    const res = await handleIntake(req({ ...VALID, category }), env());
    assert.equal(res.status, 400, category);
    assert.ok(!(await res.text()).includes(category));
  }
  assert.equal(calls.length, 0);
});

test("a sponsor can submit only contact details and a message", async () => {
  const fields = {
    category: "sponsorship", name: "Test Sponsor", email: "sponsor@example.org",
    question: "We would like to discuss funding a public project.", confirm: "yes",
  };
  const res = await handleIntake(req(fields), env());
  assert.equal(res.status, 303);
  assert.equal(calls.length, 1);
});

test("commissioned requests still need an authorization status", async () => {
  const { authorization, ...fields } = VALID;
  assert.equal((await handleIntake(req({ ...fields, category: "commission" }), env())).status, 400);
  assert.equal((await handleIntake(req(fields), env())).status, 400);
  assert.equal(calls.length, 0);
});

test("a delivery that hangs ends in a generic 503, never a success redirect", async () => {
  globalThis.fetch = (url, init) => new Promise((resolve, reject) => {
    init.signal?.addEventListener("abort", () => reject(init.signal.reason));
  });
  const pending = handleIntake(req(VALID), env(), { deliveryTimeoutMs: 20 });
  const res = await Promise.race([pending, new Promise((r) => setTimeout(r, 1000, null))]);
  assert.ok(res, "the request did not finish within one second");
  assert.equal(res.status, 503);
  assert.equal(res.headers.get("Location"), null);
});

test("only a created issue counts as delivered", async () => {
  for (const status of [200, 202, 301, 401, 403, 404, 410, 422, 429, 500, 502]) {
    globalThis.fetch = async () => new Response("detail", { status });
    const res = await handleIntake(req(VALID), env());
    assert.equal(res.status, 503, `downstream ${status}`);
    assert.equal(res.headers.get("Location"), null);
  }
});

test("the message says when the outcome is unknown", async () => {
  const text = async (reply) => {
    globalThis.fetch = reply;
    return (await handleIntake(req(VALID), env())).text();
  };
  for (const status of [401, 403, 404, 422, 429]) {
    assert.match(await text(async () => new Response("", { status })), /could not be recorded/, `downstream ${status}`);
  }
  for (const status of [200, 202, 500, 502, 504]) {
    assert.match(await text(async () => new Response("", { status })), /may or may not have been recorded/, `downstream ${status}`);
  }
  assert.match(await text(async () => { throw new Error("network down"); }), /may or may not have been recorded/);
});

// ---- the module must start on the Workers runtime, which is stricter than Node.js about exports

test("the Worker exports only a handler, functions, and plain objects", () => {
  assert.equal(typeof worker.fetch, "function");
  for (const [name, value] of Object.entries(intake)) {
    assert.ok(typeof value === "function" || (typeof value === "object" && value !== null), `${name} is a ${typeof value}`);
  }
});

// ---- the published form and the Worker must agree

test("the email check in the browser matches what the Worker accepts", async () => {
  const html = await readFile(new URL("../work.html", import.meta.url), "utf8");
  const pattern = new RegExp(`^(?:${html.match(/<input [^>]*name="email"[^>]*\spattern="([^"]+)"/)[1]})$`, "v");
  for (const [email, fits] of [
    ["name@example.org", true], ["first.last+tag@mail.example.co.uk", true], ["a@b.co", true],
    ["name@example", false], ["name@example.c", false], ["name@", false], ["a b@example.org", false], ["a@b@example.org", false],
  ]) {
    assert.equal(pattern.test(email), fits, `browser: ${email}`);
    assert.equal(intake.validate(new URLSearchParams({ ...VALID, email })) !== null, fits, `Worker: ${email}`);
  }
});

test("work.html offers exactly the options and lengths the Worker accepts", async () => {
  const html = await readFile(new URL("../work.html", import.meta.url), "utf8");
  for (const [name, accepted] of Object.entries({ category: CATEGORY, authorization: AUTHORIZATION, publication: PUBLICATION })) {
    const select = html.match(new RegExp(`<select [^>]*name="${name}"[^>]*>(.*?)</select>`, "s"))[1];
    const values = [...select.matchAll(/<option value="([^"]*)"/g)].map((m) => m[1]).filter(Boolean);
    assert.deepEqual(values.sort(), Object.keys(accepted).sort(), name);
  }
  for (const [name, [max, required]] of Object.entries(FIELDS)) {
    const tag = html.match(new RegExp(`<(?:input|textarea) [^>]*name="${name}"[^>]*>`))[0];
    assert.ok(tag.includes(`maxlength="${max}"`), `${name} maxlength`);
    assert.equal(/\srequired\b/.test(tag), required, `${name} required`);
  }
});
