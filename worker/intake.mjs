// THOR-SEC research-request intake.
// The only server-side route on the Cloudflare mirror: POST /api/request.
// Accepts a plain HTML form, validates it, and files a private issue in the
// intake repository. Stores no visitor telemetry (no IP, User-Agent, location,
// cookies, or raw headers). Every other path is served from static assets.

const INTAKE_PATH = "/api/request";
const INTAKE_REPO = "codethor0/thor-sec-intake";
const SUCCESS_URL = "https://codethor0.github.io/thor-sec/request-received.html";
const ALLOWED_ORIGINS = new Set([
  "https://codethor0.github.io",
  "https://thor-sec.codethor0.workers.dev",
]);
const MAX_BODY_BYTES = 24 * 1024;
const HONEYPOT = "website";
// How long to wait for the private queue before telling the visitor to use email.
const DELIVERY_TIMEOUT_MS = 10_000;

// value: [label in the private record, private title prefix]
const CATEGORY = {
  commission: ["Commissioned research or review", "Research request"],
  sponsorship: ["Sponsorship, grant or other funding", "Sponsorship inquiry"],
  collaboration: ["Academic or open-source collaboration", "Collaboration inquiry"],
  other: ["Media or general question", "General inquiry"],
};
// Forms that predate the category field only took commissioned research.
const DEFAULT_CATEGORY = "commission";

const AUTHORIZATION = {
  owner: "Owner or authorized representative of the systems",
  written: "Written authorization exists",
  planning: "Planning or scoping only",
  other: "Not applicable or not sure yet",
};
const PUBLICATION = {
  public: "Public",
  delayed: "Delayed publication",
  private: "Private",
  unsure: "Not sure",
};

// name: [maxLength, required, singleLine]
const FIELDS = {
  name: [120, true, true],
  email: [254, true, true],
  organization: [200, false, true],
  question: [2500, true, false],
  objective: [1500, false, false],
  scope: [2000, false, false],
  timeline: [200, false, true],
  budget: [200, false, true],
  notes: [2500, false, false],
};

const LABELS = {
  category: "Request type",
  name: "Name",
  email: "Email",
  organization: "Organization",
  question: "Question or message",
  objective: "Objective / intended use",
  scope: "Scope / systems involved",
  authorization: "Authorization status",
  timeline: "Timeline",
  budget: "Budget range",
  publication: "Publication preference",
  notes: "Notes",
};

const SECURITY_HEADERS = {
  "Cache-Control": "no-store",
  "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Permissions-Policy": "accelerometer=(), camera=(), geolocation=(), microphone=(), payment=(), usb=()",
  "X-Robots-Tag": "noindex",
};

const CONTROL = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/;
const EMAIL = /^[^\s@<>()[\]\\,;:"]+@[^\s@<>()[\]\\,;:"]+\.[^\s@<>()[\]\\,;:"]{2,}$/;

function reply(status, message, extra = {}) {
  const body = `${message}\n\nIf this keeps happening, email codethor@gmail.com instead.\n`;
  return new Response(status === 303 ? null : body, {
    status,
    headers: { ...SECURITY_HEADERS, "Content-Type": "text/plain; charset=utf-8", ...extra },
  });
}

const accepted = () => reply(303, "", { Location: SUCCESS_URL });

export function validate(params) {
  const out = {};
  for (const [field, [max, required, singleLine]] of Object.entries(FIELDS)) {
    let value = (params.get(field) || "").replace(/\r\n?/g, "\n").trim();
    if (CONTROL.test(value)) return null;
    if (singleLine && value.includes("\n")) return null;
    if (value.length > max) return null;
    if (required && !value) return null;
    out[field] = value;
  }
  if (!EMAIL.test(out.email)) return null;
  const category = params.get("category") || DEFAULT_CATEGORY;
  if (!Object.hasOwn(CATEGORY, category)) return null;
  [out.category, out.titlePrefix] = CATEGORY[category];
  // Authorization only matters when there are systems to examine.
  const authorization = params.get("authorization") || (category === "commission" ? "" : "other");
  if (!Object.hasOwn(AUTHORIZATION, authorization)) return null;
  out.authorization = AUTHORIZATION[authorization];
  const publication = params.get("publication") || "unsure";
  if (!Object.hasOwn(PUBLICATION, publication)) return null;
  out.publication = PUBLICATION[publication];
  if (params.get("confirm") !== "yes") return null;
  return out;
}

// Stops @mentions and #references in submitted text from notifying anyone.
const quiet = (s) => s.replace(/@/g, "@​").replace(/#(\d)/g, "#​$1");

function fence(value) {
  const longest = Math.max(2, ...(value.match(/`+/g) || []).map((r) => r.length));
  const f = "`".repeat(longest + 1);
  return `${f}text\n${value || "(not provided)"}\n${f}`;
}

export function buildIssue(data, requestId, submittedAt) {
  const who = data.organization || data.name;
  const title = quiet(`${data.titlePrefix}: ${who} - ${data.question}`.replace(/\s+/g, " ")).slice(0, 120);
  // The validated reply address must copy exactly, so it is the one field left as typed.
  // Nothing inside a code block notifies anyone.
  const sections = Object.keys(LABELS).map((k) => `### ${LABELS[k]}\n\n${fence(k === "email" ? data[k] : quiet(data[k]))}`);
  const body = [
    `Request ID: \`${requestId}\``,
    `Submitted (UTC): ${submittedAt}`,
    "",
    ...sections,
    "",
    "Submission is for discussion only and does not create an engagement.",
  ].join("\n");
  return { title, body };
}

// Reads at most maxBytes from the request body. Returns null as soon as the
// limit is exceeded and cancels the rest of the stream, so an oversized body
// is never buffered in full, whatever Content-Length claims.
export async function readBody(request, maxBytes = MAX_BODY_BYTES) {
  if (!request.body) return "";
  const reader = request.body.getReader();
  const chunks = [];
  let total = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > maxBytes) {
      await reader.cancel().catch(() => {});
      return null;
    }
    chunks.push(value);
  }
  const bytes = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return new TextDecoder().decode(bytes);
}

export async function handleIntake(request, env, { deliveryTimeoutMs = DELIVERY_TIMEOUT_MS } = {}) {
  if (request.method !== "POST") return reply(405, "Method not allowed.", { Allow: "POST" });
  if (!ALLOWED_ORIGINS.has(request.headers.get("Origin") || "")) return reply(403, "Request origin not allowed.");
  const type = (request.headers.get("Content-Type") || "").split(";")[0].trim().toLowerCase();
  if (type !== "application/x-www-form-urlencoded") return reply(415, "Unsupported content type.");
  if (Number(request.headers.get("Content-Length") || 0) > MAX_BODY_BYTES) return reply(413, "Request too large.");

  // Rate limiting is mandatory: a missing binding or a limiter error fails closed.
  if (!env.INTAKE_LIMITER) return reply(503, "The request form is temporarily unavailable.");
  let limited;
  try {
    limited = (await env.INTAKE_LIMITER.limit({ key: INTAKE_PATH })).success !== true;
  } catch {
    return reply(503, "The request form is temporarily unavailable.");
  }
  if (limited) return reply(429, "Too many requests. Please try again in a minute.");

  const raw = await readBody(request);
  if (raw === null) return reply(413, "Request too large.");
  const params = new URLSearchParams(raw);

  // Form fillers and browser extensions can fill the hidden field for a real person,
  // so never show the confirmation page for a request that was not recorded.
  if (params.get(HONEYPOT)) return reply(400, "The request was not recorded because it looked automated. A form filler or browser extension can cause this.");

  const data = validate(params);
  if (!data) return reply(400, "The request is missing required fields or contains invalid values. Please go back and check the form.");

  if (!env.INTAKE_GITHUB_TOKEN) return reply(503, "The request form is temporarily unavailable.");
  const { title, body } = buildIssue(data, crypto.randomUUID(), new Date().toISOString());
  let status = 0;
  try {
    const res = await fetch(`https://api.github.com/repos/${INTAKE_REPO}/issues`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.INTAKE_GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "thor-sec-intake",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ title, body }),
      signal: AbortSignal.timeout(deliveryTimeoutMs),
    });
    status = res.status;
  } catch {
    // Timeout or network failure: GitHub may or may not have saved the request.
  }
  if (status === 201) return accepted();
  // Only a 4xx answer shows that nothing was saved.
  if (status >= 400 && status < 500) return reply(503, "The request could not be recorded right now.");
  return reply(503, "The request could not be confirmed. It may or may not have been recorded. Sending it again is fine, even if that creates a duplicate.");
}

// The Workers runtime used for local development does not start if a named export is a bare string
// or number, so the constants the tests need are shared through one object.
export const constants = {
  INTAKE_PATH,
  INTAKE_REPO,
  SUCCESS_URL,
  ALLOWED_ORIGINS,
  MAX_BODY_BYTES,
  HONEYPOT,
  DELIVERY_TIMEOUT_MS,
  CATEGORY,
  DEFAULT_CATEGORY,
  AUTHORIZATION,
  PUBLICATION,
  FIELDS,
};

export default {
  async fetch(request, env) {
    if (new URL(request.url).pathname === INTAKE_PATH) return handleIntake(request, env);
    return env.ASSETS.fetch(request);
  },
};
