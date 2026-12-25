/**
 * Validated registry of safe frontend UI actions for the global Genie assistant.
 * Never executes arbitrary URLs, JavaScript, SQL, or model-generated DOM selectors.
 */

export type GenieActionTarget =
  | "home"
  | "restaurants"
  | "cart"
  | "profile"
  | "addresses"
  | "preferences"
  | "orders"
  | "genie"
  | "login"
  | "register";

export interface ValidatedUIAction {
  type: "navigate" | "highlight";
  target: GenieActionTarget;
  route: string;
}

const ALLOWED_TARGETS: Record<GenieActionTarget, string> = {
  home: "/",
  restaurants: "/restaurants",
  cart: "/genie",
  profile: "/profile",
  addresses: "/profile",
  preferences: "/profile",
  orders: "/orders",
  genie: "/genie",
  login: "/login",
  register: "/register",
};

export function validateUIAction(raw: unknown): ValidatedUIAction | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  const type = obj.type === "highlight" ? "highlight" : obj.type === "navigate" ? "navigate" : null;
  const target = typeof obj.target === "string" ? (obj.target as GenieActionTarget) : null;
  if (!type || !target || !(target in ALLOWED_TARGETS)) {
    return null;
  }
  return {
    type,
    target,
    route: ALLOWED_TARGETS[target],
  };
}

export function detectLocalNavigationAction(text: string): ValidatedUIAction | null {
  const t = text.trim().toLowerCase();
  if (!t) return null;
  if (/\b(?:open|go\s+to|show)\s+(?:my\s+)?profile\b/.test(t)) {
    return { type: "navigate", target: "profile", route: "/profile" };
  }
  if (/\b(?:open|go\s+to|show|manage)\s+(?:my\s+)?address(?:es)?\b/.test(t)) {
    return { type: "navigate", target: "addresses", route: "/profile" };
  }
  if (/\b(?:open|go\s+to|show)\s+(?:my\s+)?preferences?\b/.test(t)) {
    return { type: "navigate", target: "preferences", route: "/profile" };
  }
  if (/\b(?:open|browse|go\s+to|show)\s+(?:the\s+)?restaurants?\b/.test(t)) {
    return { type: "navigate", target: "restaurants", route: "/restaurants" };
  }
  if (/\b(?:open|go\s+to|show|view)\s+(?:my\s+)?cart\b/.test(t)) {
    return { type: "navigate", target: "cart", route: "/genie" };
  }
  if (/\b(?:open|go\s+to|show|view)\s+(?:my\s+)?orders?\b/.test(t)) {
    return { type: "navigate", target: "orders", route: "/orders" };
  }
  if (/\b(?:open|go\s+to)\s+(?:the\s+)?home(?:\s+page)?\b/.test(t)) {
    return { type: "navigate", target: "home", route: "/" };
  }
  if (/\b(?:log\s*in|sign\s*in)\b/.test(t)) {
    return { type: "navigate", target: "login", route: "/login" };
  }
  if (/\b(?:register|sign\s*up|create\s+account)\b/.test(t)) {
    return { type: "navigate", target: "register", route: "/register" };
  }
  return null;
}
