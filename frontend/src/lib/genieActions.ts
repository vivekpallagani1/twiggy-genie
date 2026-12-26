/**
 * Validated registry of safe frontend UI actions for the global Genie assistant.
 * Never executes arbitrary URLs, JavaScript, SQL, or model-generated DOM selectors.
 */

export type GenieActionTarget =
  | "home"
  | "restaurants"
  | "restaurant_menu"
  | "cart"
  | "profile"
  | "addresses"
  | "preferences"
  | "orders"
  | "order_tracking"
  | "genie"
  | "chat_history"
  | "login"
  | "register"
  | "back"
  | "forward"
  | "scroll_down"
  | "scroll_up"
  | "scroll_top"
  | "scroll_bottom";

export interface ValidatedUIAction {
  type: "navigate" | "highlight" | "scroll";
  target: GenieActionTarget;
  route: string;
}

const ALLOWED_TARGETS: Record<GenieActionTarget, string> = {
  home: "/",
  restaurants: "/restaurants",
  restaurant_menu: "/restaurants",
  cart: "/genie",
  profile: "/profile",
  addresses: "/profile",
  preferences: "/profile",
  orders: "/orders",
  order_tracking: "/orders",
  genie: "/genie",
  chat_history: "/genie",
  login: "/login",
  register: "/register",
  back: "__back__",
  forward: "__forward__",
  scroll_down: "__scroll_down__",
  scroll_up: "__scroll_up__",
  scroll_top: "__scroll_top__",
  scroll_bottom: "__scroll_bottom__",
};

export function validateUIAction(raw: unknown): ValidatedUIAction | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  const type =
    obj.type === "highlight"
      ? "highlight"
      : obj.type === "scroll"
        ? "scroll"
        : obj.type === "navigate"
          ? "navigate"
          : null;
  const target = typeof obj.target === "string" ? (obj.target as GenieActionTarget) : null;
  if (!type || !target || !(target in ALLOWED_TARGETS)) {
    return null;
  }
  const rawRoute = typeof obj.route === "string" ? obj.route.trim() : "";
  let route = ALLOWED_TARGETS[target];
  if (target === "addresses" && rawRoute === "/profile#addresses") {
    route = "/profile#addresses";
  } else if (target === "restaurants" && /^\/restaurants\?[a-zA-Z0-9_=&%+.+-]+$/.test(rawRoute)) {
    route = rawRoute;
  } else if (
    target === "restaurant_menu" &&
    /^\/restaurants\/R\d{3}(?:\?dish=D\d{4})?$/.test(rawRoute)
  ) {
    route = rawRoute;
  } else if (
    (target === "orders" || target === "order_tracking") &&
    /^\/orders\/ord_[a-zA-Z0-9_-]+$/.test(rawRoute)
  ) {
    route = rawRoute;
  }
  return {
    type,
    target,
    route,
  };
}

export function normalizeSafeNavigationSpeech(text: string): string {
  return text
    .trim()
    .toLowerCase()
    .replace(/[!.?]+$/, "")
    .replace(/\b(?:gini|geni|jeanie|g-e)\s+(?:chart|chat)\b|\bg-e-chart\b/g, "genie chat")
    .replace(/\bgenie\s+chart\b/g, "genie chat")
    .replace(/\bideal\s+mode\b/g, "idle mode")
    .replace(/\boder\b/g, "order")
    .replace(/\s+/g, " ");
}

export function detectLocalNavigationAction(text: string, currentPath?: string): ValidatedUIAction | null {
  const t = normalizeSafeNavigationSpeech(text);
  if (!t) return null;
  if (/\b(?:open|go\s+to|navigate\s+to|show|view|take\s+me\s+to)\s+(?:my\s+)?profile\b/.test(t)) {
    return { type: "navigate", target: "profile", route: "/profile" };
  }
  if (/\b(?:open|go\s+to|navigate\s+to|show|view|manage|take\s+me\s+to)\s+(?:my\s+)?address(?:es)?\b/.test(t)) {
    return { type: "navigate", target: "addresses", route: "/profile#addresses" };
  }
  if (/\b(?:open|go\s+to|navigate\s+to|show|take\s+me\s+to)\s+(?:my\s+)?preferences?\b/.test(t)) {
    return { type: "navigate", target: "preferences", route: "/profile" };
  }
  if (/\b(?:open|go\s+to|navigate\s+to|show|view)\s+(?:the\s+)?menu\b/.test(t)) {
    const restMatch = /^\/restaurants\/(R\d{3})/.exec(currentPath || "");
    if (restMatch) {
      return { type: "scroll", target: "scroll_down", route: "__scroll_down__" };
    }
    return { type: "navigate", target: "restaurants", route: "/restaurants" };
  }
  if (/\b(?:open|browse|go\s+to|navigate\s+to|show|take\s+me\s+to)\s+(?:me\s+)?(?:the\s+)?restaurants?\b/.test(t)) {
    return { type: "navigate", target: "restaurants", route: "/restaurants" };
  }
  if (/\b(?:open|go\s+to|navigate\s+to|show|view|take\s+me\s+to)\s+(?:me\s+)?(?:my\s+)?cart\b/.test(t)) {
    return { type: "navigate", target: "cart", route: "/genie" };
  }
  if (/\b(?:track)\s+(?:my\s+)?(?:latest\s+)?order\b/.test(t)) {
    return { type: "navigate", target: "order_tracking", route: "/orders" };
  }
  if (/\b(?:open|go\s+to|navigate\s+to|show|view|take\s+me\s+to)\s+(?:me\s+)?(?:my\s+)?orders?\b/.test(t)) {
    return { type: "navigate", target: "orders", route: "/orders" };
  }
  if (/^(?:go\s+home|take\s+me\s+home|open\s+home(?:\s+page)?|go\s+to\s+(?:the\s+)?home(?:\s+page)?|navigate\s+to\s+(?:the\s+)?home(?:\s+page)?)$/.test(t)) {
    return { type: "navigate", target: "home", route: "/" };
  }
  if (/\b(?:open|go\s+to|navigate\s+to|show|take\s+me\s+to)\s+(?:the\s+|my\s+)?(?:genie\s+chat|chatbot|ai\s+chat|chat\s+history)(?:\s+page)?\b/.test(t)) {
    return { type: "navigate", target: "genie", route: "/genie" };
  }
  if (/\b(?:take\s+me\s+back|go\s+back|previous\s+page)\b/.test(t)) {
    return { type: "navigate", target: "back", route: "__back__" };
  }
  if (/\b(?:go\s+forward)\b/.test(t)) {
    return { type: "navigate", target: "forward", route: "__forward__" };
  }
  if (/\b(?:scroll\s+to\s+top|go\s+to\s+(?:the\s+)?top|back\s+to\s+top)\b/.test(t)) {
    return { type: "scroll", target: "scroll_top", route: "__scroll_top__" };
  }
  if (/\b(?:scroll\s+to\s+bottom|go\s+to\s+(?:the\s+)?bottom)\b/.test(t)) {
    return { type: "scroll", target: "scroll_bottom", route: "__scroll_bottom__" };
  }
  if (/\b(?:scroll\s+down)\b/.test(t)) {
    return { type: "scroll", target: "scroll_down", route: "__scroll_down__" };
  }
  if (/\b(?:scroll\s+up)\b/.test(t)) {
    return { type: "scroll", target: "scroll_up", route: "__scroll_up__" };
  }
  if (/\b(?:log\s*in|sign\s*in)\b/.test(t)) {
    return { type: "navigate", target: "login", route: "/login" };
  }
  if (/\b(?:register|sign\s*up|create\s+account)\b/.test(t)) {
    return { type: "navigate", target: "register", route: "/register" };
  }
  return null;
}
