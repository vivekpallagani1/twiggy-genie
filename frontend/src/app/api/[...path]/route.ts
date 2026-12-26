import { NextRequest } from "next/server";
import { isSafeProxyPathSegments, resolveBackendBaseUrl } from "@/lib/proxy";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 300;

const FORWARDED_REQUEST_HEADERS = [
  "authorization",
  "content-type",
  "cookie",
  "idempotency-key",
  "last-event-id",
  "origin",
  "referer",
  "x-refresh-mode",
];

async function proxyRequest(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const { path } = await context.params;
  if (!isSafeProxyPathSegments(path)) {
    return Response.json(
      { error: { code: "INVALID_PROXY_PATH", message: "Invalid API path." } },
      { status: 400, headers: { "cache-control": "no-store" } },
    );
  }

  const targetUrl = `${resolveBackendBaseUrl()}/api/${path.join("/")}${request.nextUrl.search}`;

  const headers = new Headers();
  for (const name of FORWARDED_REQUEST_HEADERS) {
    const val = request.headers.get(name);
    if (val) {
      headers.set(name, val);
    }
  }
  if (!headers.has("origin")) {
    headers.set("origin", request.nextUrl.origin);
  }

  const method = request.method.toUpperCase();
  const hasBody = method !== "GET" && method !== "HEAD";
  const body = hasBody ? await request.arrayBuffer() : undefined;

  let upstream: Response;
  try {
    upstream = await fetch(targetUrl, {
      method,
      headers,
      body,
      redirect: "manual",
      signal: AbortSignal.timeout(90_000),
    });
  } catch {
    return Response.json(
      {
        error: {
          code: "BACKEND_UNAVAILABLE",
          message: "Our service is starting up. Please wait a moment.",
        },
      },
      {
        status: 503,
        headers: {
          "cache-control": "no-store",
          vary: "Cookie, Authorization, Origin",
        },
      },
    );
  }

  const respHeaders = new Headers();
  const contentType = upstream.headers.get("content-type");
  if (
    (upstream.status === 502 || upstream.status === 503 || upstream.status === 504) &&
    (!contentType || !contentType.toLowerCase().includes("application/json"))
  ) {
    return Response.json(
      {
        error: {
          code: "BACKEND_UNAVAILABLE",
          message: "Our service is starting up. Please wait a moment.",
        },
      },
      {
        status: upstream.status,
        headers: {
          "cache-control": "no-store",
          vary: "Cookie, Authorization, Origin",
        },
      },
    );
  }
  if (contentType) respHeaders.set("content-type", contentType);
  respHeaders.set("vary", "Cookie, Authorization, Origin");
  const xAccel = upstream.headers.get("x-accel-buffering");
  if (xAccel) respHeaders.set("x-accel-buffering", xAccel);

  // Forward all Set-Cookie headers verbatim (refresh token rotation & logout)
  const forwardedSetCookies: string[] = [];
  const getSetCookie = (upstream.headers as unknown as { getSetCookie?: () => string[] })
    .getSetCookie;
  if (typeof getSetCookie === "function") {
    for (const cookieVal of getSetCookie.call(upstream.headers)) {
      respHeaders.append("set-cookie", cookieVal);
      forwardedSetCookies.push(cookieVal);
    }
  } else {
    const singleCookie = upstream.headers.get("set-cookie");
    if (singleCookie) {
      respHeaders.append("set-cookie", singleCookie);
      forwardedSetCookies.push(singleCookie);
    }
  }

  // Never allow authenticated, cookie-setting, SSE, or mutating responses to be publicly cached.
  const isSensitive =
    hasBody ||
    Boolean(request.headers.get("authorization")) ||
    Boolean(request.headers.get("cookie")) ||
    forwardedSetCookies.length > 0 ||
    Boolean(contentType && contentType.toLowerCase().includes("text/event-stream"));
  const cacheControl = upstream.headers.get("cache-control");
  respHeaders.set("cache-control", isSensitive || !cacheControl ? "no-store" : cacheControl);

  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: respHeaders,
  });
}

export async function GET(
  req: NextRequest,
  ctx: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  return proxyRequest(req, ctx);
}

export async function POST(
  req: NextRequest,
  ctx: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  return proxyRequest(req, ctx);
}

export async function PATCH(
  req: NextRequest,
  ctx: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  return proxyRequest(req, ctx);
}

export async function PUT(
  req: NextRequest,
  ctx: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  return proxyRequest(req, ctx);
}

export async function DELETE(
  req: NextRequest,
  ctx: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  return proxyRequest(req, ctx);
}
