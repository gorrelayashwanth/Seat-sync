// Cloudflare Pages Function: forwards every /api/* request to the SeatSync backend.
// The browser only ever talks to *.pages.dev, so session cookies stay first-party
// (httpOnly, SameSite) and no CORS is needed. The raw body is passed through
// untouched, so portal webhook signatures still verify.
//
// Set BACKEND_URL (for example https://xxxx.trycloudflare.com) as a Pages secret.

interface Env {
  BACKEND_URL: string;
}

const HOP_BY_HOP = ["connection", "keep-alive", "transfer-encoding", "upgrade", "host"];

export const onRequest = async (context: { request: Request; env: Env }): Promise<Response> => {
  const { request, env } = context;
  const backend = (env.BACKEND_URL || "").replace(/\/+$/, "");
  if (!backend) {
    return new Response(JSON.stringify({ detail: "The SeatSync backend is not configured (BACKEND_URL)." }), {
      status: 503,
      headers: { "Content-Type": "application/json" },
    });
  }
  const url = new URL(request.url);
  const target = backend + url.pathname + url.search;
  const headers = new Headers(request.headers);
  HOP_BY_HOP.forEach((h) => headers.delete(h));
  headers.set("X-Forwarded-Host", url.host);
  headers.set("X-Forwarded-Proto", "https");

  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body: ["GET", "HEAD"].includes(request.method) ? undefined : request.body,
      redirect: "manual",
    });
    const out = new Headers();
    upstream.headers.forEach((v, k) => {
      if (k.toLowerCase() !== "set-cookie") out.append(k, v);
    });
    // pages.dev is always HTTPS, so mark session cookies Secure even if the backend did not.
    for (const c of upstream.headers.getSetCookie()) {
      out.append("Set-Cookie", /;\s*secure/i.test(c) ? c : c + "; Secure");
    }
    out.set("Cache-Control", out.get("Cache-Control") || "no-store");
    return new Response(upstream.body, { status: upstream.status, statusText: upstream.statusText, headers: out });
  } catch {
    return new Response(JSON.stringify({ detail: "The SeatSync backend is offline. Start it on the host laptop." }), {
      status: 502,
      headers: { "Content-Type": "application/json" },
    });
  }
};
