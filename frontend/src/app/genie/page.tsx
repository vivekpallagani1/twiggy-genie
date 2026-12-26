"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Loader2,
  Menu,
  MessageSquarePlus,
  Send,
  ShoppingBag,
  Sparkles,
  Square,
  Trash2,
  Wrench,
  X,
} from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { CartPanel } from "@/components/CartPanel";
import { LiveOrderTrackerCard } from "@/components/LiveOrderTrackerCard";
import { OrderConfirmationCard } from "@/components/OrderConfirmationCard";
import { AlertBanner, Button, Card, Input, Spinner } from "@/components/ui";
import { ApiClientError, api } from "@/lib/api";
import { validateUIAction, detectLocalNavigationAction } from "@/lib/genieActions";
import { parseIdleCommand } from "@/lib/voice";
import { formatRupeesFromPaise } from "@/lib/format";
import { resolveDishImage } from "@/lib/foodImages";
import { FormattedAssistantMessage } from "@/components/FormattedAssistantMessage";
import type {
  CartOut,
  ChatMessageOut,
  OrderOut,
  OrderPreviewResponse,
  ParsedSSEEvent,
  SessionSummaryOut,
} from "@/lib/types";

interface ToolTraceItem {
  id: string;
  tool: string;
  status: "running" | "done" | "error";
  args?: Record<string, unknown>;
  detail?: string;
}

const TOOL_LABELS: Record<string, string> = {
  search_restaurants: "Finding delicious options",
  search_dishes: "Finding delicious options",
  get_menu: "Exploring the menu",
  get_profile: "Checking your dietary profile",
  add_to_cart: "Updating your cart",
  update_cart: "Updating your cart",
  remove_from_cart: "Updating your cart",
  clear_cart: "Clearing your cart",
  view_cart: "Reviewing your cart",
  preview_order: "Reviewing your order",
  track_order: "Checking your delivery status",
  cancel_order: "Cancelling order",
  get_order_history: "Checking past orders",
};

const EXAMPLE_PROMPTS = [
  "Find top-rated vegetarian South Indian dishes under ₹300",
  "Show me spicy paneer dishes available near me",
  "Preview my current cart for ordering",
  "Where is my latest order?",
];

export default function GeniePage() {
  const { user, loading: authLoading } = useAuth();
  const router = useRouter();

  const [sessions, setSessions] = useState<SessionSummaryOut[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessageOut[]>([]);
  const [cart, setCart] = useState<CartOut | null>(null);

  const [loadingInit, setLoadingInit] = useState(true);
  const [cartMutating, setCartMutating] = useState(false);
  const [cartError, setCartError] = useState<string | null>(null);

  const [composer, setComposer] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [streamingText, setStreamingText] = useState("");
  const [toolTrace, setToolTrace] = useState<ToolTraceItem[]>([]);
  const [traceExpanded, setTraceExpanded] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);

  // Trusted Confirmation State
  const [preview, setPreview] = useState<OrderPreviewResponse | null>(null);
  const [previewSource, setPreviewSource] = useState<"genie" | "manual">("genie");
  const [awaitingHighValueSecondStep, setAwaitingHighValueSecondStep] = useState(false);
  const [staleReason, setStaleReason] = useState<string | null>(null);
  const [confirmError, setConfirmError] = useState<string | null>(null);
  const [confirmSubmitting, setConfirmSubmitting] = useState(false);
  const [placedOrder, setPlacedOrder] = useState<OrderOut | null>(null);

  // Mobile drawers
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [cartSheetOpen, setCartSheetOpen] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const refreshCart = useCallback(async () => {
    try {
      const c = await api.getCart();
      setCart(c);
    } catch {
      // ignore transient
    }
  }, []);

  useEffect(() => {
    const onCartUpdated = () => {
      void refreshCart();
      setPreview(null);
      setAwaitingHighValueSecondStep(false);
      setStaleReason(null);
    };
    const onPreviewUpdated = (e: Event) => {
      const detail = (e as CustomEvent<Record<string, unknown>>).detail;
      const p = (detail?.preview ?? detail) as OrderPreviewResponse | undefined;
      if (p && p.confirmation_id && Array.isArray(p.items)) {
        setPreview(p);
        setPreviewSource("genie");
        setAwaitingHighValueSecondStep(p.second_approval_status === "AWAITING_SECOND_APPROVAL");
        setStaleReason(null);
        setConfirmError(null);
        setPlacedOrder(null);
      }
    };
    const onTurnComplete = (e: Event) => {
      const detail = (e as CustomEvent<{ source?: string; sessionId?: string }>).detail;
      if (detail?.source === "floating" && detail.sessionId && detail.sessionId === activeSessionId) {
        void api.getGenieSession(detail.sessionId).then((res) => setMessages(res.messages)).catch(() => null);
      }
    };
    window.addEventListener("twiggy:cart-updated", onCartUpdated);
    window.addEventListener("twiggy:preview-updated", onPreviewUpdated);
    window.addEventListener("twiggy:genie-turn-complete", onTurnComplete);
    return () => {
      window.removeEventListener("twiggy:cart-updated", onCartUpdated);
      window.removeEventListener("twiggy:preview-updated", onPreviewUpdated);
      window.removeEventListener("twiggy:genie-turn-complete", onTurnComplete);
    };
  }, [activeSessionId, refreshCart]);

  const loadSessionDetail = useCallback(async (sessionId: string) => {
    try {
      const detail = await api.getGenieSession(sessionId);
      setActiveSessionId(detail.session.id);
      setMessages(detail.messages);
      setPreview(null);
      setAwaitingHighValueSecondStep(false);
      setStaleReason(null);
      setConfirmError(null);
      const lastOrderId = detail.session.context?.last_order_id;
      if (typeof lastOrderId === "string" && lastOrderId) {
        try {
          const ord = await api.trackOrder(lastOrderId);
          setPlacedOrder(ord);
        } catch {
          setPlacedOrder(null);
        }
      } else {
        setPlacedOrder(null);
      }
    } catch (err) {
      setChatError(err instanceof ApiClientError ? err.message : "Could not load conversation.");
    }
  }, []);

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace("/login?next=/genie");
      return;
    }
    if (!user) return;

    let cancelled = false;
    async function init() {
      setLoadingInit(true);
      try {
        const [sessionList, currentCart] = await Promise.all([
          api.listGenieSessions(),
          api.getCart(),
        ]);
        if (cancelled) return;
        setSessions(sessionList);
        setCart(currentCart);
        if (sessionList.length > 0) {
          await loadSessionDetail(sessionList[0].id);
        } else {
          const created = await api.createGenieSession("New Food Order");
          if (cancelled) return;
          setSessions([created]);
          setActiveSessionId(created.id);
          setMessages([]);
        }
      } catch (err) {
        if (!cancelled) {
          setChatError(err instanceof ApiClientError ? err.message : "Could not initialize Genie.");
        }
      } finally {
        if (!cancelled) setLoadingInit(false);
      }
    }
    void init();
    return () => {
      cancelled = true;
    };
  }, [authLoading, user, router, loadSessionDetail]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamingText, toolTrace, preview, placedOrder]);

  async function handleNewConversation() {
    setChatError(null);
    try {
      const created = await api.createGenieSession("New Food Order");
      setSessions((prev) => [created, ...prev]);
      setActiveSessionId(created.id);
      setMessages([]);
      setPreview(null);
      setAwaitingHighValueSecondStep(false);
      setStaleReason(null);
      setConfirmError(null);
      setPlacedOrder(null);
      setSidebarOpen(false);
    } catch (err) {
      setChatError(err instanceof ApiClientError ? err.message : "Could not create conversation.");
    }
  }

  function handleSSEEvent(ev: ParsedSSEEvent) {
    const data = ev.data;
    switch (ev.event) {
      case "message_start":
        break;
      case "tool_start": {
        const toolName = String(data.tool ?? "tool");
        const id = `${toolName}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
        setToolTrace((prev) => [
          ...prev,
          {
            id,
            tool: toolName,
            status: "running",
            args: (data.arguments as Record<string, unknown>) || undefined,
          },
        ]);
        break;
      }
      case "tool_end": {
        const toolName = String(data.tool ?? "tool");
        setToolTrace((prev) => {
          const idx = prev.findIndex((t) => t.tool === toolName && t.status === "running");
          if (idx === -1) {
            return [...prev, { id: `${toolName}-${Date.now()}`, tool: toolName, status: "done" }];
          }
          const copy = [...prev];
          copy[idx] = { ...copy[idx], status: "done" };
          return copy;
        });
        break;
      }
      case "tool_error": {
        const toolName = String(data.tool ?? "tool");
        const errMsg = String(data.error ?? "Tool error");
        setToolTrace((prev) => {
          const idx = prev.findIndex((t) => t.tool === toolName && t.status === "running");
          if (idx === -1) {
            return [
              ...prev,
              { id: `${toolName}-${Date.now()}`, tool: toolName, status: "error", detail: errMsg },
            ];
          }
          const copy = [...prev];
          copy[idx] = { ...copy[idx], status: "error", detail: errMsg };
          return copy;
        });
        break;
      }
      case "ui_action": {
        const action = validateUIAction(data);
        if (action) {
          if (action.type === "scroll") {
            if (action.target === "scroll_down") window.scrollBy({ top: 480, behavior: "smooth" });
            else if (action.target === "scroll_up") window.scrollBy({ top: -480, behavior: "smooth" });
            else if (action.target === "scroll_top") window.scrollTo({ top: 0, behavior: "smooth" });
            else if (action.target === "scroll_bottom") {
              window.scrollTo({ top: document.documentElement.scrollHeight, behavior: "smooth" });
            }
          } else if (action.target === "back") {
            router.back();
          } else if (action.target === "forward") {
            router.forward();
          } else if (action.route !== "/genie") {
            router.push(action.route);
          }
        }
        break;
      }
      case "cart_updated":
        if (data.cart && typeof data.cart === "object") {
          setCart(data.cart as CartOut);
        } else {
          void refreshCart();
        }
        setPreview(null);
        setAwaitingHighValueSecondStep(false);
        setStaleReason(null);
        break;
      case "order_preview": {
        const p = (data.preview ?? data) as OrderPreviewResponse;
        if (p && p.confirmation_id && Array.isArray(p.items)) {
          setPreview(p);
          setPreviewSource("genie");
          setAwaitingHighValueSecondStep(p.second_approval_status === "AWAITING_SECOND_APPROVAL");
          setStaleReason(null);
          setConfirmError(null);
          setPlacedOrder(null);
        }
        break;
      }
      case "confirmation_required": {
        const p = data.preview as OrderPreviewResponse | undefined;
        if (p && p.confirmation_id && Array.isArray(p.items)) {
          setPreview(p);
          setPreviewSource("genie");
          setAwaitingHighValueSecondStep(p.second_approval_status === "AWAITING_SECOND_APPROVAL");
          setStaleReason(null);
          setConfirmError(null);
          setPlacedOrder(null);
        }
        break;
      }
      case "high_value_confirmation_required": {
        setAwaitingHighValueSecondStep(true);
        setConfirmError(null);
        break;
      }
      case "order_placed": {
        const ord = (data.order ?? data) as OrderOut;
        if (ord && ord.id) {
          setPlacedOrder(ord);
          setPreview(null);
          setAwaitingHighValueSecondStep(false);
          void refreshCart();
        }
        break;
      }
      case "text_delta":
        setStreamingText((prev) => prev + String(data.delta ?? ""));
        break;
      case "clarification_required":
        if (data.question) {
          setStreamingText(String(data.question));
        }
        break;
      case "error":
        setChatError(String(data.message ?? "Genie encountered an error."));
        break;
      case "message_complete":
        break;
      default:
        break;
    }
  }

  async function sendMessage(textToSend?: string) {
    const content = (textToSend ?? composer).trim();
    if (!content || !activeSessionId || streaming) return;

    setChatError(null);
    setComposer("");
    setStreaming(true);
    setStreamingText("");
    setToolTrace([]);

    const optimisticUser: ChatMessageOut = {
      id: `local-${Date.now()}`,
      role: "user",
      content,
      tool_calls: null,
      tool_results: null,
      metadata: null,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUser]);

    if (parseIdleCommand(content)) {
      const idleMsg: ChatMessageOut = {
        id: `local-bot-${Date.now()}`,
        role: "assistant",
        content: "Going idle now. Say 'Hey Genie' or message me whenever you're ready!",
        tool_calls: null,
        tool_results: null,
        metadata: null,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, idleMsg]);
      setStreaming(false);
      return;
    }

    const localNav = detectLocalNavigationAction(content, "/genie");
    if (localNav) {
      let targetRoute = localNav.route;
      if (localNav.target === "order_tracking") {
        try {
          const orders = await api.listOrders();
          if (orders.length > 0) {
            targetRoute = `/orders/${orders[0].id}`;
          }
        } catch {
          // fall back to /orders
        }
      }
      const alreadyThere = targetRoute === "/genie";
      const navMsg: ChatMessageOut = {
        id: `local-bot-${Date.now()}`,
        role: "assistant",
        content:
          localNav.type === "scroll"
            ? "Scrolling the page."
            : localNav.target === "back"
              ? "Going back to the previous page."
              : alreadyThere
                ? "You're already on the Genie Chat page."
                : `Opening ${localNav.target.replace("_", " ")}.`,
        tool_calls: null,
        tool_results: null,
        metadata: null,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, navMsg]);
      if (typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent("twiggy:genie-turn-complete", {
            detail: {
              source: "page",
              sessionId: activeSessionId,
              reply: navMsg.content,
              messageId: navMsg.id,
              turnAt: Date.now(),
            },
          }),
        );
      }
      setStreaming(false);
      if (localNav.type === "scroll") {
        if (localNav.target === "scroll_down") window.scrollBy({ top: 480, behavior: "smooth" });
        else if (localNav.target === "scroll_up") window.scrollBy({ top: -480, behavior: "smooth" });
        else if (localNav.target === "scroll_top") window.scrollTo({ top: 0, behavior: "smooth" });
        else if (localNav.target === "scroll_bottom") window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
      } else if (localNav.target === "back") {
        router.back();
      } else if (localNav.target === "forward") {
        router.forward();
      } else if (targetRoute !== "/genie") {
        router.push(targetRoute);
      }
      return;
    }

    const controller = new AbortController();
    abortRef.current = controller;
    const timeoutId = window.setTimeout(() => controller.abort(), 30000);

    try {
      await api.streamGenieMessage(activeSessionId, content, handleSSEEvent, controller.signal);
      const detail = await api.getGenieSession(activeSessionId);
      setMessages(detail.messages);
      setStreamingText("");
      await refreshCart();
      const updatedList = await api.listGenieSessions();
      setSessions(updatedList);
      const lastBot = [...detail.messages].reverse().find((m) => m.role === "assistant");
      if (lastBot && typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent("twiggy:genie-turn-complete", {
            detail: {
              source: "page",
              sessionId: activeSessionId,
              reply: lastBot.content,
              messageId: lastBot.id,
            },
          }),
        );
      }
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        setChatError("Generation stopped.");
      } else if (err instanceof ApiClientError) {
        setChatError(err.message);
      } else {
        setChatError("Streaming connection interrupted.");
      }
    } finally {
      window.clearTimeout(timeoutId);
      setStreaming(false);
      abortRef.current = null;
    }
  }

  function invalidatePreviewIfMutated() {
    if (preview) {
      setStaleReason("Cart changed — please request a fresh order preview.");
      setAwaitingHighValueSecondStep(false);
    }
  }

  async function handleUpdateCartItem(itemId: string, quantity: number) {
    setCartMutating(true);
    setCartError(null);
    try {
      const updated = await api.updateCartItem(itemId, quantity);
      setCart(updated);
      invalidatePreviewIfMutated();
    } catch (err) {
      setCartError(err instanceof ApiClientError ? err.message : "Could not update cart.");
    } finally {
      setCartMutating(false);
    }
  }

  async function handleRemoveCartItem(itemId: string) {
    setCartMutating(true);
    setCartError(null);
    try {
      const updated = await api.removeCartItem(itemId);
      setCart(updated);
      invalidatePreviewIfMutated();
    } catch (err) {
      setCartError(err instanceof ApiClientError ? err.message : "Could not remove item.");
    } finally {
      setCartMutating(false);
    }
  }

  async function handleClearCart() {
    setCartMutating(true);
    setCartError(null);
    try {
      const updated = await api.clearCart();
      setCart(updated);
      setPreview(null);
      setStaleReason(null);
      setAwaitingHighValueSecondStep(false);
    } catch (err) {
      setCartError(err instanceof ApiClientError ? err.message : "Could not clear cart.");
    } finally {
      setCartMutating(false);
    }
  }

  async function handleManualPreview() {
    setCartMutating(true);
    setCartError(null);
    setConfirmError(null);
    try {
      const p = await api.previewOrder();
      setPreview(p);
      setPreviewSource("manual");
      setAwaitingHighValueSecondStep(false);
      setStaleReason(null);
      setPlacedOrder(null);
    } catch (err) {
      setCartError(err instanceof ApiClientError ? err.message : "Could not preview order.");
    } finally {
      setCartMutating(false);
    }
  }

  async function handleApproveFirst(confirmationId: string, idempotencyKey: string) {
    setConfirmSubmitting(true);
    setConfirmError(null);
    try {
      if (previewSource === "genie" && activeSessionId) {
        const res = await api.approveGenieOrder(activeSessionId, confirmationId, idempotencyKey);
        if (res.status === "AWAITING_HIGH_VALUE_APPROVAL") {
          setAwaitingHighValueSecondStep(true);
        } else if (res.order) {
          setPlacedOrder(res.order);
          setPreview(null);
          setAwaitingHighValueSecondStep(false);
          await refreshCart();
          const detail = await api.getGenieSession(activeSessionId);
          setMessages(detail.messages);
        }
      } else {
        await api.approveOrderFirst(confirmationId);
        if (preview?.requires_high_value_confirm) {
          setAwaitingHighValueSecondStep(true);
        } else {
          const order = await api.placeOrder(confirmationId, idempotencyKey);
          setPlacedOrder(order);
          setPreview(null);
          await refreshCart();
        }
      }
    } catch (err) {
      setConfirmError(err instanceof ApiClientError ? err.message : "Approval failed.");
    } finally {
      setConfirmSubmitting(false);
    }
  }

  async function handleApproveHighValue(confirmationId: string, idempotencyKey: string) {
    setConfirmSubmitting(true);
    setConfirmError(null);
    try {
      if (previewSource === "genie" && activeSessionId) {
        const res = await api.approveGenieHighValue(
          activeSessionId,
          confirmationId,
          idempotencyKey,
        );
        if (res.order) {
          setPlacedOrder(res.order);
          setPreview(null);
          setAwaitingHighValueSecondStep(false);
          await refreshCart();
          const detail = await api.getGenieSession(activeSessionId);
          setMessages(detail.messages);
        }
      } else {
        await api.approveOrderHighValue(confirmationId);
        const order = await api.placeOrder(confirmationId, idempotencyKey);
        setPlacedOrder(order);
        setPreview(null);
        setAwaitingHighValueSecondStep(false);
        await refreshCart();
      }
    } catch (err) {
      setConfirmError(err instanceof ApiClientError ? err.message : "High-value approval failed.");
    } finally {
      setConfirmSubmitting(false);
    }
  }

  if (authLoading || loadingInit) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center p-8">
        <Spinner label="Starting Twiggy Genie workspace..." />
      </div>
    );
  }

  return (
    <div className="flex flex-col bg-brand-cream">

      {/* Mobile Workspace Bar */}
      <div className="lg:hidden flex items-center justify-between px-4 py-2 bg-white border-b border-brand-border">
        <Button size="sm" variant="outline" onClick={() => setSidebarOpen(true)}>
          <Menu className="w-4 h-4" aria-hidden="true" />
          Chats
        </Button>
        <span className="text-sm font-semibold text-brand-ink">Genie Workspace</span>
        <Button size="sm" variant="secondary" onClick={() => setCartSheetOpen(true)}>
          <ShoppingBag className="w-4 h-4" aria-hidden="true" />
          Cart ({cart?.items.length ?? 0})
        </Button>
      </div>

      <div className="flex-1 max-w-[1440px] w-full mx-auto grid grid-cols-1 lg:grid-cols-12 gap-4 p-4 sm:p-6">
        {/* Left Sidebar (Desktop) */}
        <aside className="hidden lg:flex lg:col-span-3 flex-col gap-3">
          <Card className="p-4 flex flex-col gap-3 h-[calc(100vh-140px)]">
            <Button onClick={handleNewConversation} className="w-full">
              <MessageSquarePlus className="w-4 h-4" aria-hidden="true" />
              New Conversation
            </Button>
            <div className="flex-1 overflow-y-auto space-y-1.5 pr-1">
              {sessions.map((s) => (
                <div
                  key={s.id}
                  className={`group flex items-center gap-1 rounded-xl text-sm transition-colors ${
                    s.id === activeSessionId
                      ? "bg-brand-orange-soft text-brand-orange-dark font-semibold"
                      : "hover:bg-slate-100 text-brand-ink"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => void loadSessionDetail(s.id)}
                    className="flex-1 min-w-0 text-left px-3 py-2.5"
                  >
                    <p className="truncate">{s.title || "Food Ordering Chat"}</p>
                    <p className="text-xs text-brand-muted">
                      {new Date(s.updated_at).toLocaleDateString()}
                    </p>
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete conversation ${s.title || s.id}`}
                    title="Delete conversation"
                    onClick={async () => {
                      try {
                        await api.deleteGenieSession(s.id);
                        const remaining = sessions.filter((x) => x.id !== s.id);
                        setSessions(remaining);
                        if (s.id === activeSessionId) {
                          if (remaining.length > 0) {
                            await loadSessionDetail(remaining[0].id);
                          } else {
                            await handleNewConversation();
                          }
                        }
                      } catch {
                        setChatError("Could not delete conversation.");
                      }
                    }}
                    className="mr-1.5 rounded-lg p-1.5 text-slate-400 opacity-0 group-hover:opacity-100 hover:bg-rose-50 hover:text-rose-600 focus:opacity-100"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
            <div className="pt-3 border-t border-brand-border text-xs text-brand-muted space-y-1">
              <p>
                Diet: <strong className="text-brand-ink">{user?.diet}</strong>
              </p>
              <p>
                City: <strong className="text-brand-ink">{user?.city || "Not set"}</strong>
              </p>
              <Link href="/profile" className="text-brand-orange-dark underline block">
                Edit profile &amp; addresses
              </Link>
            </div>
          </Card>
        </aside>

        {/* Main Chat Panel */}
        <main className="lg:col-span-6 flex flex-col h-[calc(100vh-190px)] lg:h-[calc(100vh-140px)]">
          <Card className="flex-1 flex flex-col overflow-hidden">
            <div className="flex-1 overflow-y-auto p-4 sm:p-5 space-y-4">
              {messages.length === 0 && !streaming && (
                <div className="py-6 text-center space-y-4">
                  <div className="w-12 h-12 rounded-2xl bg-brand-orange-soft text-brand-orange-dark flex items-center justify-center mx-auto">
                    <Sparkles className="w-6 h-6" aria-hidden="true" />
                  </div>
                  <div>
                    <h1 className="text-xl font-bold text-brand-ink">
                      What are you craving today?
                    </h1>
                    <p className="text-sm text-brand-muted mt-1">
                      Genie uses authenticated MCP tools to search safe dishes, build your cart, and
                      request explicit confirmation before any order is placed.
                    </p>
                  </div>
                  <div className="flex flex-wrap justify-center gap-2">
                    {EXAMPLE_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => void sendMessage(prompt)}
                        className="text-xs px-3 py-2 rounded-full border border-orange-200 bg-orange-50/70 text-brand-orange-dark hover:bg-orange-100 transition-colors"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((msg) => {
                const recDishes: Array<{
                  id: string;
                  name: string;
                  restaurant_id?: string;
                  restaurant_name?: string;
                  price_rupees: number;
                  rating: number;
                  eta_minutes?: number;
                  veg_type?: string;
                }> = [];
                if (msg.role === "assistant" && Array.isArray(msg.tool_results)) {
                  for (const tr of msg.tool_results) {
                    const r = tr?.result as { items?: Array<Record<string, unknown>> } | undefined;
                    if (tr?.name === "search_dishes" && Array.isArray(r?.items)) {
                      for (const item of r.items.slice(0, 3)) {
                        if (item?.id && item?.name) {
                          recDishes.push({
                            id: String(item.id),
                            name: String(item.name),
                            restaurant_id: item.restaurant_id ? String(item.restaurant_id) : undefined,
                            restaurant_name: item.restaurant_name ? String(item.restaurant_name) : undefined,
                            price_rupees: Number(item.price_rupees || 0),
                            rating: Number(item.rating || 0),
                            eta_minutes: item.eta_minutes ? Number(item.eta_minutes) : undefined,
                            veg_type: item.veg_type ? String(item.veg_type) : undefined,
                          });
                        }
                      }
                    }
                  }
                }
                return (
                  <div
                    key={msg.id}
                    className={`flex flex-col gap-2 animate-fade-up ${msg.role === "user" ? "items-end" : "items-start"}`}
                  >
                    <div
                      className={`max-w-[85%] rounded-3xl px-4 py-3 text-base leading-relaxed shadow-sm ${
                        msg.role === "user"
                          ? "bg-brand-orange-dark text-white whitespace-pre-wrap"
                          : "bg-brand-cream border border-brand-border text-brand-ink"
                      }`}
                    >
                      {msg.role === "user" ? (
                        msg.content
                      ) : (
                        <FormattedAssistantMessage content={msg.content} />
                      )}
                    </div>
                    {recDishes.length > 0 && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 max-w-[92%] w-full">
                        {recDishes.map((d) => {
                          const img = resolveDishImage(d.name, d.veg_type);
                          return (
                            <Link
                              key={d.id}
                              href={d.restaurant_id ? `/restaurants/${d.restaurant_id}?dish=${d.id}` : "/restaurants"}
                              className="flex items-start gap-3 rounded-2xl border border-brand-border bg-white p-3 shadow-sm hover:border-brand-orange transition-colors"
                            >
                              {img.src ? (
                                <img
                                  src={img.src}
                                  alt={img.alt}
                                  className="w-16 h-16 rounded-xl object-cover shrink-0 border border-brand-border"
                                />
                              ) : (
                                <div className="w-16 h-16 rounded-xl bg-orange-50 shrink-0" />
                              )}
                              <div className="min-w-0 flex-1 space-y-0.5">
                                <p className="text-sm font-semibold text-brand-ink leading-snug">{d.name}</p>
                                {d.restaurant_name && (
                                  <p className="text-xs text-brand-muted leading-snug">{d.restaurant_name}</p>
                                )}
                                <p className="text-xs font-semibold text-brand-orange-dark">
                                  ₹{d.price_rupees} • ★ {d.rating}
                                  {d.eta_minutes ? ` • ~${d.eta_minutes} min` : ""}
                                </p>
                                <span className="inline-block text-[11px] font-semibold text-brand-orange-dark underline pt-0.5">
                                  View Dish →
                                </span>
                              </div>
                            </Link>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}

              {/* Live Tool Trace */}
              {toolTrace.length > 0 && (
                <div className="rounded-xl border border-brand-border bg-orange-50/40 p-3 space-y-2">
                  <button
                    type="button"
                    onClick={() => setTraceExpanded((v) => !v)}
                    className="w-full flex items-center justify-between text-xs font-semibold text-brand-ink"
                  >
                    <span className="inline-flex items-center gap-1.5">
                      <Wrench className="w-3.5 h-3.5 text-brand-orange-dark" aria-hidden="true" />
                      MCP Tool Activity ({toolTrace.length})
                    </span>
                    {traceExpanded ? (
                      <ChevronDown className="w-4 h-4" aria-hidden="true" />
                    ) : (
                      <ChevronRight className="w-4 h-4" aria-hidden="true" />
                    )}
                  </button>
                  <ul className="space-y-1">
                    {toolTrace.map((t) => (
                      <li key={t.id} className="text-xs flex items-center gap-2 text-brand-ink">
                        {t.status === "running" ? (
                          <Loader2
                            className="w-3.5 h-3.5 animate-spin text-brand-orange-dark shrink-0"
                            aria-hidden="true"
                          />
                        ) : t.status === "error" ? (
                          <X className="w-3.5 h-3.5 text-red-700 shrink-0" aria-hidden="true" />
                        ) : (
                          <CheckCircle2
                            className="w-3.5 h-3.5 text-emerald-700 shrink-0"
                            aria-hidden="true"
                          />
                        )}
                        <span>{TOOL_LABELS[t.tool] || t.tool}</span>
                        {traceExpanded && (
                          <span className="font-mono text-[11px] text-brand-muted">
                            ({t.tool})
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {streaming && (
                <div className="flex justify-start">
                  <div className="max-w-[85%] rounded-2xl px-4 py-3 text-sm bg-slate-100 text-brand-ink whitespace-pre-wrap">
                    {streamingText || (
                      <span className="inline-flex items-center gap-2 text-brand-muted">
                        <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                        Genie is working...
                      </span>
                    )}
                  </div>
                </div>
              )}

              {/* Trusted Order Confirmation Card */}
              {preview && (
                <OrderConfirmationCard
                  key={preview.confirmation_id}
                  preview={preview}
                  awaitingHighValueSecondStep={awaitingHighValueSecondStep}
                  submitting={confirmSubmitting}
                  staleReason={staleReason}
                  error={confirmError}
                  onApproveFirst={handleApproveFirst}
                  onApproveHighValue={handleApproveHighValue}
                  onDecline={() => {
                    setPreview(null);
                    setAwaitingHighValueSecondStep(false);
                    setConfirmError(null);
                  }}
                  onRequestNewPreview={handleManualPreview}
                />
              )}

              {/* Placed Order Live G3 Tracker */}
              {placedOrder && (
                <div className="space-y-2">
                  <AlertBanner
                    tone="success"
                    title={`Order Placed (${placedOrder.status})`}
                    message={`Order ${placedOrder.id} at ${placedOrder.restaurant_name} for ${formatRupeesFromPaise(placedOrder.total_paise)} is confirmed.`}
                  />
                  <LiveOrderTrackerCard
                    orderId={placedOrder.id}
                    initialOrder={placedOrder}
                    compact
                    onOrderUpdated={(updated) => setPlacedOrder(updated)}
                  />
                </div>
              )}

              {chatError && <AlertBanner tone="error" message={chatError} />}
              <div ref={messagesEndRef} />
            </div>

            {/* Sticky Composer */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void sendMessage();
              }}
              className="p-3 sm:p-4 border-t border-brand-border bg-white flex items-center gap-2"
            >
              <Input
                aria-label="Message Genie"
                value={composer}
                onChange={(e) => setComposer(e.target.value)}
                placeholder="Ask Genie for dishes, budgets, spice levels, or order previews..."
                disabled={streaming}
              />
              {streaming ? (
                <Button
                  type="button"
                  variant="danger"
                  onClick={() => abortRef.current?.abort()}
                  aria-label="Stop generation"
                >
                  <Square className="w-4 h-4" aria-hidden="true" />
                  Stop
                </Button>
              ) : (
                <Button type="submit" disabled={!composer.trim()} aria-label="Send message">
                  <Send className="w-4 h-4" aria-hidden="true" />
                  Send
                </Button>
              )}
            </form>
          </Card>
        </main>

        {/* Right Cart Panel (Desktop) */}
        <aside className="hidden lg:block lg:col-span-3">
          <CartPanel
            cart={cart}
            mutating={cartMutating}
            error={cartError}
            onUpdateQuantity={handleUpdateCartItem}
            onRemoveItem={handleRemoveCartItem}
            onClearCart={handleClearCart}
            onPreviewOrder={handleManualPreview}
          />
        </aside>
      </div>

      {/* Mobile Sessions Drawer */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-50 bg-black/40 lg:hidden flex">
          <div className="w-72 bg-white h-full p-4 flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <span className="font-semibold">Conversations</span>
              <button type="button" onClick={() => setSidebarOpen(false)} aria-label="Close">
                <X className="w-5 h-5" />
              </button>
            </div>
            <Button onClick={handleNewConversation} className="w-full">
              New Conversation
            </Button>
            <div className="flex-1 overflow-y-auto space-y-1.5">
              {sessions.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => {
                    void loadSessionDetail(s.id);
                    setSidebarOpen(false);
                  }}
                  className={`w-full text-left px-3 py-2 rounded-xl text-sm ${
                    s.id === activeSessionId
                      ? "bg-brand-orange-soft text-brand-orange-dark font-semibold"
                      : "hover:bg-slate-100"
                  }`}
                >
                  {s.title || "Food Ordering Chat"}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Mobile Cart Sheet */}
      {cartSheetOpen && (
        <div className="fixed inset-0 z-50 bg-black/40 lg:hidden flex justify-end">
          <div className="w-full max-w-sm bg-brand-cream h-full p-4 overflow-y-auto space-y-3">
            <div className="flex items-center justify-between">
              <span className="font-semibold">Authoritative Cart</span>
              <button type="button" onClick={() => setCartSheetOpen(false)} aria-label="Close">
                <X className="w-5 h-5" />
              </button>
            </div>
            <CartPanel
              cart={cart}
              mutating={cartMutating}
              error={cartError}
              onUpdateQuantity={handleUpdateCartItem}
              onRemoveItem={handleRemoveCartItem}
              onClearCart={handleClearCart}
              onPreviewOrder={async () => {
                await handleManualPreview();
                setCartSheetOpen(false);
              }}
            />
          </div>
        </div>
      )}
    </div>
  );
}
