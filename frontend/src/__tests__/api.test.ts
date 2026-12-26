import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, refreshCookieSession, setAccessToken } from "@/lib/api";

describe("api client cookie refresh", () => {
  beforeEach(() => {
    setAccessToken(null);
    vi.restoreAllMocks();
  });

  it("deduplicates concurrent refreshCookieSession calls", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          access_token: "tok-123",
          token_type: "bearer",
          expires_in_seconds: 900,
          scope: "user:web",
          user: { id: "u1", email: "a@example.com" },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const [r1, r2] = await Promise.all([refreshCookieSession(), refreshCookieSession()]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(r1?.access_token).toBe("tok-123");
    expect(r2?.access_token).toBe("tok-123");
    const [, init] = fetchMock.mock.calls[0];
    expect(init.credentials).toBe("include");
    expect((init.headers as Record<string, string>)["X-Refresh-Mode"]).toBe("cookie");
  });

  it("sends X-Refresh-Mode: cookie on login", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ status: "ready", database: "ok" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            access_token: "tok-login",
            token_type: "bearer",
            expires_in_seconds: 900,
            scope: "user:web",
            user: { id: "u1", email: "a@example.com" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
    vi.stubGlobal("fetch", fetchMock);

    const res = await api.login({ email: "a@example.com", password: "Password123!" });
    expect(res.access_token).toBe("tok-login");
    const [, init] = fetchMock.mock.calls[1];
    expect((init.headers as Headers).get("X-Refresh-Mode")).toBe("cookie");
  });

  it("retries login automatically on 502 cold-start response and notifies callback", async () => {
    vi.useFakeTimers();
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response("<html>502</html>", { status: 502 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ status: "ready", database: "ok" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            access_token: "tok-after-wake",
            token_type: "bearer",
            expires_in_seconds: 900,
            scope: "user:web",
            user: { id: "u1", email: "a@example.com" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
    vi.stubGlobal("fetch", fetchMock);
    const onColdStart = vi.fn();

    const p = api.login({ email: "a@example.com", password: "Password123!" }, { onColdStart });
    await vi.runAllTimersAsync();
    const res = await p;
    expect(res.access_token).toBe("tok-after-wake");
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(onColdStart).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
  });

  it("waits for readiness before register and recovers without auto-login if 502 drops register response", async () => {
    vi.useFakeTimers();
    const fetchMock = vi
      .fn()
      // 1. /api/ready -> 502 cold start
      .mockResolvedValueOnce(new Response("<html>502</html>", { status: 502 }))
      // 2. /api/ready -> 200 ready
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ status: "ready", database: "ok" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      // 3. /api/auth/register -> 502 after DB commit
      .mockResolvedValueOnce(new Response("<html>502</html>", { status: 502 }))
      // 4. /api/ready -> 200 ready
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ status: "ready", database: "ok" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      // 5. /api/auth/login probe -> 200 (confirms account exists)
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            access_token: "probe-tok",
            token_type: "bearer",
            expires_in_seconds: 900,
            scope: "user:web",
            user: { id: "u1", email: "new@example.com" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      // 6. /api/auth/logout -> 204 (clears session so register never auto-logs in)
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    vi.stubGlobal("fetch", fetchMock);
    const onColdStart = vi.fn();

    const p = api.register(
      { email: "new@example.com", password: "Password123!" },
      { onColdStart },
    );
    await vi.runAllTimersAsync();
    const res = await p;
    expect(res.user.email).toBe("new@example.com");
    expect(onColdStart).toHaveBeenCalled();
    vi.useRealTimers();
  });
});
