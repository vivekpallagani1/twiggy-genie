import { consumeSSEStream } from "./sse";
import type {
  AddressResponse,
  AuthTokenResponse,
  AuthUserSummary,
  CartOut,
  MenuResponse,
  OrderOut,
  OrderPreviewResponse,
  ParsedSSEEvent,
  PreferenceSummaryResponse,
  ProfileResponse,
  RestaurantOut,
  RestaurantSearchResponse,
  SessionApprovalResponse,
  SessionDetailOut,
  SessionSummaryOut,
} from "./types";

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail?: unknown;

  constructor(status: number, code: string, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (configured && configured.trim()) {
    return configured.trim().replace(/\/+$/, "");
  }
  if (typeof window !== "undefined") {
    // Use same-origin Next.js API proxy (/api/[...path]) so HttpOnly SameSite=Lax cookies work in production.
    return "";
  }
  return process.env.BACKEND_INTERNAL_URL?.trim().replace(/\/+$/, "") || "http://127.0.0.1:8000";
}

// Access token lives strictly in memory; refresh token lives strictly in HttpOnly cookie.
let inMemoryAccessToken: string | null = null;
let refreshInFlight: Promise<AuthTokenResponse | null> | null = null;

export function setAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function getAccessToken(): string | null {
  return inMemoryAccessToken;
}

async function parseErrorResponse(res: Response): Promise<ApiClientError> {
  try {
    const body = (await res.json()) as {
      error?: { code?: string; message?: string; detail?: unknown };
      detail?: unknown;
    };
    if (body?.error) {
      return new ApiClientError(
        res.status,
        body.error.code || "API_ERROR",
        body.error.message || `Request failed (${res.status})`,
        body.error.detail,
      );
    }
    if (typeof body?.detail === "string") {
      return new ApiClientError(res.status, "VALIDATION_ERROR", body.detail);
    }
    if (Array.isArray(body?.detail) && body.detail.length > 0) {
      const first = body.detail[0] as { msg?: string };
      return new ApiClientError(
        res.status,
        "VALIDATION_ERROR",
        first?.msg || "Validation failed.",
        body.detail,
      );
    }
  } catch {
    // Non-JSON error body
  }
  if (COLD_START_STATUSES.has(res.status)) {
    return new ApiClientError(
      res.status,
      "BACKEND_UNAVAILABLE",
      "Our service is starting up. Please wait a moment.",
    );
  }
  return new ApiClientError(res.status, "HTTP_ERROR", `Request failed with status ${res.status}`);
}

const COLD_START_STATUSES = new Set([502, 503, 504]);

export async function waitForBackendReady(opts?: {
  onColdStart?: () => void;
  maxWaitMs?: number;
}): Promise<boolean> {
  const maxWaitMs = opts?.maxWaitMs ?? 90_000;
  const deadline = Date.now() + maxWaitMs;
  let notified = false;

  while (Date.now() < deadline) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 12_000);
    const startedAt = Date.now();
    try {
      const res = await fetch(`${getApiBaseUrl()}/api/ready`, {
        method: "GET",
        cache: "no-store",
        signal: controller.signal,
      });
      if (res.ok) {
        return true;
      }
      if (!COLD_START_STATUSES.has(res.status)) {
        return true;
      }
      if (!notified) {
        notified = true;
        opts?.onColdStart?.();
      }
    } catch {
      if (!notified) {
        notified = true;
        opts?.onColdStart?.();
      }
    } finally {
      clearTimeout(timer);
    }

    if (!notified && Date.now() - startedAt > 1500) {
      notified = true;
      opts?.onColdStart?.();
    }
    const remaining = deadline - Date.now();
    if (remaining <= 0) break;
    await new Promise((r) => setTimeout(r, Math.min(2500, remaining)));
  }
  return false;
}

export async function refreshCookieSession(): Promise<AuthTokenResponse | null> {
  if (refreshInFlight) {
    return refreshInFlight;
  }
  refreshInFlight = (async () => {
    for (let attempt = 0; attempt < 2; attempt += 1) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 65_000);
      try {
        const res = await fetch(`${getApiBaseUrl()}/api/auth/refresh`, {
          method: "POST",
          credentials: "include",
          headers: {
            "Content-Type": "application/json",
            "X-Refresh-Mode": "cookie",
          },
          body: JSON.stringify({}),
          signal: controller.signal,
        });
        if (COLD_START_STATUSES.has(res.status) && attempt === 0) {
          await new Promise((r) => setTimeout(r, 2500));
          continue;
        }
        if (!res.ok) {
          inMemoryAccessToken = null;
          return null;
        }
        const data = (await res.json()) as AuthTokenResponse;
        inMemoryAccessToken = data.access_token;
        return data;
      } catch {
        if (attempt === 0) {
          await new Promise((r) => setTimeout(r, 2000));
          continue;
        }
        return null;
      } finally {
        clearTimeout(timer);
      }
    }
    return null;
  })().finally(() => {
    refreshInFlight = null;
  });
  return refreshInFlight;
}

async function apiFetch<T>(
  path: string,
  options: RequestInit & {
    skipAuth?: boolean;
    retryOn401?: boolean;
    retryOnColdStart?: boolean;
    onColdStart?: () => void;
    timeoutMs?: number;
  } = {},
): Promise<T> {
  const {
    skipAuth = false,
    retryOn401 = true,
    retryOnColdStart = false,
    onColdStart,
    timeoutMs = 65_000,
    headers: customHeaders,
    ...rest
  } = options;
  const headers = new Headers(customHeaders);
  if (!headers.has("Content-Type") && rest.body !== undefined) {
    headers.set("Content-Type", "application/json");
  }
  if (!skipAuth && inMemoryAccessToken) {
    headers.set("Authorization", `Bearer ${inMemoryAccessToken}`);
  }

  const maxAttempts = retryOnColdStart ? 3 : 1;

  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), timeoutMs);
    const signal = rest.signal || controller.signal;

    try {
      const res = await fetch(`${getApiBaseUrl()}${path}`, {
        ...rest,
        headers,
        credentials: "include",
        signal,
      });

      if (COLD_START_STATUSES.has(res.status) && attempt < maxAttempts - 1) {
        onColdStart?.();
        await new Promise((r) => setTimeout(r, 3000));
        continue;
      }

      if (res.status === 401 && !skipAuth && retryOn401) {
        const refreshed = await refreshCookieSession();
        if (refreshed) {
          headers.set("Authorization", `Bearer ${refreshed.access_token}`);
          const retryRes = await fetch(`${getApiBaseUrl()}${path}`, {
            ...rest,
            headers,
            credentials: "include",
            signal,
          });
          if (!retryRes.ok) {
            throw await parseErrorResponse(retryRes);
          }
          if (retryRes.status === 204) return undefined as T;
          return (await retryRes.json()) as T;
        }
      }

      if (!res.ok) {
        throw await parseErrorResponse(res);
      }
      if (res.status === 204) return undefined as T;
      return (await res.json()) as T;
    } catch (err) {
      if (attempt < maxAttempts - 1 && !(err instanceof ApiClientError)) {
        onColdStart?.();
        await new Promise((r) => setTimeout(r, 3000));
        continue;
      }
      throw err;
    } finally {
      clearTimeout(timeout);
    }
  }
  throw new ApiClientError(503, "BACKEND_UNAVAILABLE", "Server is waking up. Please try again.");
}

export const api = {
  // Auth
  register: async (
    payload: {
      email: string;
      password: string;
      full_name?: string;
      diet?: string;
      allergens?: string[];
      city?: string;
      default_budget_rupees?: number | null;
    },
    opts?: { onColdStart?: () => void },
  ): Promise<{ message: string; user: AuthUserSummary }> => {
    const ready = await waitForBackendReady({ onColdStart: opts?.onColdStart });
    if (!ready) {
      throw new ApiClientError(
        503,
        "BACKEND_UNAVAILABLE",
        "Our service is starting up. Please wait a moment.",
      );
    }

    try {
      return await apiFetch<{ message: string; user: AuthUserSummary }>("/api/auth/register", {
        method: "POST",
        skipAuth: true,
        retryOnColdStart: false,
        body: JSON.stringify(payload),
      });
    } catch (err) {
      const isTransient =
        !(err instanceof ApiClientError) || COLD_START_STATUSES.has(err.status);
      if (!isTransient) {
        throw err;
      }

      // Recover safely if registration succeeded in DB before proxy/gateway dropped the response.
      opts?.onColdStart?.();
      const recoveredReady = await waitForBackendReady({
        onColdStart: opts?.onColdStart,
        maxWaitMs: 60_000,
      });
      if (!recoveredReady) {
        throw new ApiClientError(
          503,
          "BACKEND_UNAVAILABLE",
          "Our service is starting up. Please wait a moment.",
        );
      }

      try {
        const probe = await apiFetch<AuthTokenResponse>("/api/auth/login", {
          method: "POST",
          skipAuth: true,
          retryOnColdStart: false,
          headers: { "X-Refresh-Mode": "cookie" },
          body: JSON.stringify({ email: payload.email, password: payload.password }),
        });
        // Preserve registration without automatic login.
        try {
          await apiFetch("/api/auth/logout", {
            method: "POST",
            skipAuth: true,
            body: JSON.stringify({}),
          });
        } catch {
          // ignore logout cleanup error
        }
        inMemoryAccessToken = null;
        return {
          message: "Account created successfully. Please log in to continue.",
          user: probe.user,
        };
      } catch (probeErr) {
        if (probeErr instanceof ApiClientError && probeErr.status === 401) {
          // Original register did not commit; safe to submit once now that backend is ready.
          return apiFetch<{ message: string; user: AuthUserSummary }>("/api/auth/register", {
            method: "POST",
            skipAuth: true,
            retryOnColdStart: false,
            body: JSON.stringify(payload),
          });
        }
        throw err;
      }
    }
  },

  login: async (
    payload: { email: string; password: string },
    opts?: { onColdStart?: () => void },
  ): Promise<AuthTokenResponse> => {
    const ready = await waitForBackendReady({ onColdStart: opts?.onColdStart });
    if (!ready) {
      throw new ApiClientError(
        503,
        "BACKEND_UNAVAILABLE",
        "Our service is starting up. Please wait a moment.",
      );
    }
    const data = await apiFetch<AuthTokenResponse>("/api/auth/login", {
      method: "POST",
      skipAuth: true,
      retryOnColdStart: true,
      onColdStart: opts?.onColdStart,
      headers: { "X-Refresh-Mode": "cookie" },
      body: JSON.stringify(payload),
    });
    inMemoryAccessToken = data.access_token;
    return data;
  },

  logout: async (): Promise<void> => {
    try {
      await apiFetch("/api/auth/logout", {
        method: "POST",
        skipAuth: true,
        body: JSON.stringify({}),
      });
    } finally {
      inMemoryAccessToken = null;
    }
  },

  me: () => apiFetch<AuthUserSummary>("/api/auth/me"),

  // Profile & Addresses
  getProfile: () => apiFetch<ProfileResponse>("/api/profile"),
  getPreferences: () => apiFetch<PreferenceSummaryResponse>("/api/profile/preferences"),
  resetPreferences: () =>
    apiFetch<PreferenceSummaryResponse>("/api/profile/preferences", {
      method: "DELETE",
    }),
  updatePreferenceSettings: (personalizationEnabled: boolean) =>
    apiFetch<PreferenceSummaryResponse>("/api/profile/preferences/settings", {
      method: "PATCH",
      body: JSON.stringify({ personalization_enabled: personalizationEnabled }),
    }),
  updateProfile: (payload: {
    full_name?: string | null;
    email?: string;
    diet?: string;
    allergens?: string[];
    city?: string | null;
    default_budget_rupees?: number | null;
  }) =>
    apiFetch<ProfileResponse>("/api/profile", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  listAddresses: () => apiFetch<AddressResponse[]>("/api/addresses"),
  createAddress: (payload: {
    label?: string | null;
    address_line: string;
    city: string;
    lat?: number | null;
    lng?: number | null;
    is_default?: boolean;
  }) =>
    apiFetch<AddressResponse>("/api/addresses", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateAddress: (
    addressId: string,
    payload: {
      label?: string | null;
      address_line?: string;
      city?: string;
      lat?: number | null;
      lng?: number | null;
      is_default?: boolean;
    },
  ) =>
    apiFetch<AddressResponse>(`/api/addresses/${addressId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteAddress: (addressId: string) =>
    apiFetch<void>(`/api/addresses/${addressId}`, { method: "DELETE" }),

  // Catalogue
  searchRestaurants: (params: Record<string, string | number | boolean | undefined>) => {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    }
    return apiFetch<RestaurantSearchResponse>(`/api/restaurants?${qs.toString()}`, {
      skipAuth: true,
    });
  },
  getRestaurant: (id: string) =>
    apiFetch<RestaurantOut>(`/api/restaurants/${id}`, { skipAuth: true }),
  getMenu: (id: string, params: Record<string, string | number | boolean | undefined> = {}) => {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    }
    return apiFetch<MenuResponse>(`/api/restaurants/${id}/menu?${qs.toString()}`, {
      skipAuth: true,
    });
  },

  // Cart
  getCart: () => apiFetch<CartOut>("/api/cart"),
  addToCart: (payload: { dish_id: string; quantity?: number; address_id?: string }) =>
    apiFetch<CartOut>("/api/cart/items", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateCartItem: (itemId: string, quantity: number) =>
    apiFetch<CartOut>(`/api/cart/items/${itemId}`, {
      method: "PATCH",
      body: JSON.stringify({ quantity }),
    }),
  removeCartItem: (itemId: string) =>
    apiFetch<CartOut>(`/api/cart/items/${itemId}`, { method: "DELETE" }),
  clearCart: () => apiFetch<CartOut>("/api/cart", { method: "DELETE" }),

  // Orders & Confirmations
  previewOrder: (addressId?: string) =>
    apiFetch<OrderPreviewResponse>("/api/orders/preview", {
      method: "POST",
      body: JSON.stringify(addressId ? { address_id: addressId } : {}),
    }),
  approveOrderFirst: (confirmationId: string) =>
    apiFetch(`/api/orders/confirmations/${confirmationId}/approve`, { method: "POST" }),
  approveOrderHighValue: (confirmationId: string) =>
    apiFetch(`/api/orders/confirmations/${confirmationId}/approve-high-value`, { method: "POST" }),
  placeOrder: (confirmationId: string, idempotencyKey: string) =>
    apiFetch<OrderOut>("/api/orders", {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify({ confirmation_id: confirmationId }),
    }),
  listOrders: () => apiFetch<OrderOut[]>("/api/orders"),
  trackOrder: (orderId: string) => apiFetch<OrderOut>(`/api/orders/${orderId}`),
  cancelOrder: (orderId: string, reason?: string) =>
    apiFetch<OrderOut>(`/api/orders/${orderId}/cancel`, {
      method: "POST",
      body: JSON.stringify(reason ? { reason } : {}),
    }),

  // Genie
  listGenieSessions: () => apiFetch<SessionSummaryOut[]>("/api/genie/sessions"),
  createGenieSession: (title?: string) =>
    apiFetch<SessionSummaryOut>("/api/genie/sessions", {
      method: "POST",
      body: JSON.stringify(title ? { title } : {}),
    }),
  getGenieSession: (sessionId: string) =>
    apiFetch<SessionDetailOut>(`/api/genie/sessions/${sessionId}`),
  approveGenieOrder: (sessionId: string, confirmationId: string, idempotencyKey: string) =>
    apiFetch<SessionApprovalResponse>(`/api/genie/sessions/${sessionId}/approve`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify({ confirmation_id: confirmationId }),
    }),
  approveGenieHighValue: (sessionId: string, confirmationId: string, idempotencyKey: string) =>
    apiFetch<SessionApprovalResponse>(`/api/genie/sessions/${sessionId}/approve-high-value`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify({ confirmation_id: confirmationId }),
    }),
  resetGenieConstraints: (sessionId: string) =>
    apiFetch<SessionSummaryOut>(`/api/genie/sessions/${sessionId}/constraints`, {
      method: "DELETE",
    }),
  deleteGenieSession: (sessionId: string) =>
    apiFetch<void>(`/api/genie/sessions/${sessionId}`, {
      method: "DELETE",
    }),
  transcribeAudio: async (
    blob: Blob,
    language: string,
  ): Promise<{ transcript: string; model: string; uncertain?: boolean }> => {
    const form = new FormData();
    const ext = blob.type.includes("wav") ? "wav" : "webm";
    form.append("audio", blob, `command.${ext}`);
    form.append("language", language);
    const headers = new Headers();
    if (inMemoryAccessToken) {
      headers.set("Authorization", `Bearer ${inMemoryAccessToken}`);
    }
    const res = await fetch(`${getApiBaseUrl()}/api/genie/transcribe`, {
      method: "POST",
      credentials: "include",
      headers,
      body: form,
    });
    if (!res.ok) {
      throw await parseErrorResponse(res);
    }
    return (await res.json()) as { transcript: string; model: string; uncertain?: boolean };
  },

  streamGenieMessage: async (
    sessionId: string,
    message: string,
    onEvent: (ev: ParsedSSEEvent) => void,
    signal?: AbortSignal,
    options?: {
      preferredLanguage?: string;
      appContext?: {
        current_route?: string;
        restaurant_id?: string;
        dish_id?: string;
        order_id?: string;
      };
    },
  ): Promise<void> => {
    const payloadBody: Record<string, unknown> = { message };
    if (options?.preferredLanguage) {
      payloadBody.preferred_language = options.preferredLanguage;
    }
    if (options?.appContext) {
      payloadBody.app_context = options.appContext;
    }
    const doFetch = async () =>
      fetch(`${getApiBaseUrl()}/api/genie/sessions/${sessionId}/stream`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          ...(inMemoryAccessToken ? { Authorization: `Bearer ${inMemoryAccessToken}` } : {}),
        },
        body: JSON.stringify(payloadBody),
        signal,
      });

    let res = await doFetch();
    if (res.status === 401) {
      const refreshed = await refreshCookieSession();
      if (refreshed) {
        res = await doFetch();
      }
    }
    if (!res.ok) {
      throw await parseErrorResponse(res);
    }
    await consumeSSEStream(res, onEvent, signal);
  },

  streamOrderEvents: async (
    orderId: string,
    onEvent: (ev: ParsedSSEEvent) => void,
    options?: { signal?: AbortSignal; lastEventId?: string | null },
  ): Promise<void> => {
    const doFetch = async () =>
      fetch(`${getApiBaseUrl()}/api/orders/${orderId}/events`, {
        method: "GET",
        credentials: "include",
        headers: {
          ...(inMemoryAccessToken ? { Authorization: `Bearer ${inMemoryAccessToken}` } : {}),
          ...(options?.lastEventId ? { "Last-Event-ID": options.lastEventId } : {}),
        },
        signal: options?.signal,
      });

    let res = await doFetch();
    if (res.status === 401) {
      const refreshed = await refreshCookieSession();
      if (refreshed) {
        res = await doFetch();
      }
    }
    if (!res.ok) {
      throw await parseErrorResponse(res);
    }
    await consumeSSEStream(res, onEvent, options?.signal);
  },
};
