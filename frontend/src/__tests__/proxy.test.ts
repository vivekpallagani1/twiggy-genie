import { beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";
import { GET } from "@/app/api/[...path]/route";
import { isSafeProxyPathSegments } from "@/lib/proxy";

describe("Same-origin API proxy security", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("rejects path traversal and malformed segments", async () => {
    expect(isSafeProxyPathSegments([".."])).toBe(false);
    expect(isSafeProxyPathSegments(["auth", "..", "admin"])).toBe(false);
    expect(isSafeProxyPathSegments(["auth\\login"])).toBe(false);
    expect(isSafeProxyPathSegments(["auth", "login"])).toBe(true);

    const req = new NextRequest("http://localhost:3000/api/auth/..");
    const res = await GET(req, { params: Promise.resolve({ path: ["auth", ".."] }) });
    expect(res.status).toBe(400);
    expect(res.headers.get("cache-control")).toBe("no-store");
  });

  it("strips untrusted x-forwarded-for and sets no-store + Vary headers", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: {
          "content-type": "application/json",
          "set-cookie": "twiggy_refresh_token=abc; HttpOnly; SameSite=Lax",
        },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const req = new NextRequest("http://localhost:3000/api/auth/me", {
      headers: {
        authorization: "Bearer tok-123",
        "x-forwarded-for": "9.9.9.9",
      },
    });
    const res = await GET(req, { params: Promise.resolve({ path: ["auth", "me"] }) });
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(res.headers.get("vary")).toContain("Authorization");
    expect(res.headers.get("set-cookie")).toContain("HttpOnly");

    const [, init] = fetchMock.mock.calls[0];
    const forwarded = init.headers as Headers;
    expect(forwarded.get("authorization")).toBe("Bearer tok-123");
    expect(forwarded.get("x-forwarded-for")).toBeNull();
  });

  it("forces no-store when upstream sends public Cache-Control on authenticated or Set-Cookie responses", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: {
          "content-type": "application/json",
          "cache-control": "public, max-age=3600",
          "set-cookie": "twiggy_refresh_token=xyz; HttpOnly",
        },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const req = new NextRequest("http://localhost:3000/api/auth/login", {
      headers: { authorization: "Bearer tok-123" },
    });
    const res = await GET(req, { params: Promise.resolve({ path: ["auth", "login"] }) });
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(res.headers.get("set-cookie")).toContain("HttpOnly");
  });
});
