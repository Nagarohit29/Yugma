import type { NextRequest } from "next/server";

async function forward(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  if (!/^\/api\/[a-z0-9/-]+$/i.test(pathname))
    return new Response(null, { status: 404 });
  const headers = new Headers();
  for (const name of ["cookie", "content-type", "origin"]) {
    const v = req.headers.get(name);
    if (v) headers.set(name, v);
  }
  const length = Number(req.headers.get("content-length") || 0);
  if (req.method !== "GET" && (!length || length > 16384))
    return Response.json({ detail: "Request too large." }, { status: 413 });
  const url = new URL(
    pathname,
    process.env.API_ORIGIN || "http://localhost:8000",
  );
  url.search = search;
  try {
    const upstream = await fetch(url, {
      headers,
      method: req.method,
      body: req.method === "GET" ? undefined : await req.text(),
      redirect: "manual",
      cache: "no-store",
      signal: AbortSignal.timeout(110000),
    });
    const output = new Headers({ "cache-control": "no-store" });
    for (const name of ["location", "content-type", "retry-after"]) {
      const v = upstream.headers.get(name);
      if (v) output.set(name, v);
    }
    for (const cookie of upstream.headers.getSetCookie())
      output.append("Set-Cookie", cookie);
    return new Response(upstream.body, {
      status: upstream.status,
      headers: output,
    });
  } catch {
    return Response.json(
      { detail: "Service unavailable. Please retry." },
      { status: 503 },
    );
  }
}
export { forward as GET, forward as POST, forward as PATCH };
