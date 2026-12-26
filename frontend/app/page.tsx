"use client";

import React, { useEffect, useState } from "react";
import {
  Send,
  ShoppingCart,
  Sparkles,
  Utensils,
  Clock,
  CheckCircle2,
  Terminal,
  Trash2,
  Plus,
  Minus,
} from "lucide-react";
import { API_URL, apiFetch, createQuickSession } from "@/lib/api";

interface ToolCall {
  tool: string;
  args: Record<string, unknown>;
  result: Record<string, unknown>;
}

interface Message {
  role: "user" | "assistant";
  content: string;
  tool_calls?: ToolCall[];
}

interface CartItem {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
}

interface CartState {
  restaurant_name?: string;
  items: CartItem[];
  subtotal: number;
  delivery_fee: number;
  total: number;
  estimated_eta_minutes: number;
}

interface OrderState {
  id: number;
  status: string;
  total: number;
  eta_minutes: number;
  history: { status: string; note: string; changed_at: string }[];
}

export default function TwiggyGeniePage() {
  const [token, setToken] = useState<string>("");
  const [diet, setDiet] = useState<string>("veg");
  const [city, setCity] = useState<string>("Bengaluru");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([
    {
      role: "assistant",
      content:
        "Hi! I'm Twiggy Genie. Tell me what you're craving (e.g., 'Order something spicy under ₹300 that arrives in 30 minutes, no peanuts').",
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [cart, setCart] = useState<CartState>({
    items: [],
    subtotal: 0,
    delivery_fee: 0,
    total: 0,
    estimated_eta_minutes: 0,
  });
  const [confirmationId, setConfirmationId] = useState<string | null>(null);
  const [activeOrder, setActiveOrder] = useState<OrderState | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    createQuickSession(diet, city)
      .then((t) => setToken(t))
      .catch((e) => setError(e.message));
  }, []);

  const refreshCart = async (authToken: string) => {
    if (!authToken) return;
    try {
      const c = await apiFetch("/api/cart", authToken);
      setCart(c);
    } catch {
      // ignore
    }
  };

  const handleProfileChange = async (newDiet: string, newCity: string) => {
    setDiet(newDiet);
    setCity(newCity);
    if (!token) return;
    try {
      await apiFetch("/api/profile", token, {
        method: "PUT",
        body: JSON.stringify({ diet: newDiet, city: newCity }),
      });
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to update profile");
    }
  };

  const sendMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || !token || loading) return;
    const userMsg = input.trim();
    setInput("");
    setError(null);
    setMessages((prev) => [...prev, { role: "user", content: userMsg }]);
    setLoading(true);

    try {
      const res = await fetch(`${API_URL}/api/chat/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ message: userMsg, session_id: sessionId }),
      });

      const reader = res.body?.getReader();
      const decoder = new TextDecoder();
      const toolCalls: ToolCall[] = [];
      let reply = "";

      if (reader) {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          const chunk = decoder.decode(value);
          for (const line of chunk.split("\n")) {
            if (!line.startsWith("data: ") || line === "data: [DONE]") continue;
            const payload = JSON.parse(line.slice(6));
            if (payload.type === "tool_call") {
              toolCalls.push(payload.data);
            } else if (payload.type === "message") {
              setSessionId(payload.session_id);
              reply = payload.reply;
            }
          }
        }
      }

      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: reply || "Done.", tool_calls: toolCalls },
      ]);
      await refreshCart(token);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Chat failed");
    } finally {
      setLoading(false);
    }
  };

  const handlePreviewOrder = async () => {
    if (!token) return;
    setError(null);
    try {
      const prev = await apiFetch("/api/orders/preview", token, { method: "POST" });
      setConfirmationId(prev.confirmation_id);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Preview failed");
    }
  };

  const handlePlaceOrder = async () => {
    if (!token || !confirmationId) return;
    setError(null);
    try {
      const order = await apiFetch("/api/orders", token, {
        method: "POST",
        body: JSON.stringify({ confirmation_id: confirmationId, high_value_confirmed: true }),
      });
      setActiveOrder(order);
      setConfirmationId(null);
      await refreshCart(token);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Order failed");
    }
  };

  const updateQty = async (dishId: string, qty: number) => {
    if (!token) return;
    try {
      const updated = await apiFetch(`/api/cart/items/${dishId}`, token, {
        method: "PUT",
        body: JSON.stringify({ quantity: qty }),
      });
      setCart(updated);
      setConfirmationId(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Update failed");
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-slate-50">
      <header className="bg-white border-b border-slate-200 px-6 py-3 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-2">
          <div className="bg-orange-500 text-white p-2 rounded-xl">
            <Sparkles className="w-5 h-5" />
          </div>
          <div>
            <h1 className="font-bold text-lg text-slate-900">Twiggy Genie</h1>
            <p className="text-xs text-slate-500">AI Food Ordering • FastAPI + MCP + Gemini</p>
          </div>
        </div>

        <div className="flex items-center gap-3 text-sm">
          <select
            value={diet}
            onChange={(e) => handleProfileChange(e.target.value, city)}
            className="border border-slate-300 rounded-lg px-3 py-1.5 bg-white"
          >
            <option value="veg">Veg</option>
            <option value="jain">Jain</option>
            <option value="eggetarian">Eggetarian</option>
            <option value="nonveg">Non-Veg</option>
          </select>
          <select
            value={city}
            onChange={(e) => handleProfileChange(diet, e.target.value)}
            className="border border-slate-300 rounded-lg px-3 py-1.5 bg-white"
          >
            <option value="Bengaluru">Bengaluru</option>
            <option value="Mumbai">Mumbai</option>
            <option value="Delhi">Delhi</option>
            <option value="Hyderabad">Hyderabad</option>
            <option value="Chennai">Chennai</option>
            <option value="Pune">Pune</option>
          </select>
        </div>
      </header>

      {error && (
        <div className="bg-red-50 border-b border-red-200 text-red-700 px-6 py-2 text-sm">
          {error}
        </div>
      )}

      <main className="flex-1 max-w-7xl w-full mx-auto p-4 md:p-6 grid grid-cols-1 lg:grid-cols-3 gap-6">
        <section className="lg:col-span-2 bg-white rounded-2xl border border-slate-200 shadow-sm flex flex-col h-[78vh]">
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {messages.map((m, idx) => (
              <div
                key={idx}
                className={`flex flex-col ${m.role === "user" ? "items-end" : "items-start"}`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm ${
                    m.role === "user"
                      ? "bg-orange-500 text-white"
                      : "bg-slate-100 text-slate-800"
                  }`}
                >
                  {m.content}
                </div>
                {m.tool_calls && m.tool_calls.length > 0 && (
                  <div className="mt-2 max-w-[85%] bg-slate-900 text-slate-100 rounded-xl p-3 text-xs space-y-1.5">
                    <div className="flex items-center gap-1.5 text-emerald-400 font-medium">
                      <Terminal className="w-3.5 h-3.5" />
                      MCP Tool Trace
                    </div>
                    {m.tool_calls.map((tc, tIdx) => (
                      <div key={tIdx} className="font-mono text-[11px] text-slate-300">
                        • {tc.tool}({JSON.stringify(tc.args)})
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {loading && (
              <div className="text-xs text-slate-400 italic">Genie is thinking & calling MCP tools...</div>
            )}
          </div>

          <form onSubmit={sendMessage} className="p-3 border-t border-slate-200 flex gap-2">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask Genie for food, e.g. 'Spicy veg under ₹300 in 30 mins'..."
              className="flex-1 border border-slate-300 rounded-xl px-4 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
            />
            <button
              type="submit"
              disabled={loading || !token}
              className="bg-orange-500 hover:bg-orange-600 disabled:opacity-50 text-white px-4 py-2 rounded-xl flex items-center gap-1.5 text-sm font-medium"
            >
              <Send className="w-4 h-4" />
              Send
            </button>
          </form>
        </section>

        <aside className="space-y-6">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5">
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-semibold text-slate-900 flex items-center gap-2">
                <ShoppingCart className="w-4 h-4 text-orange-500" />
                Your Cart
              </h2>
              {cart.estimated_eta_minutes > 0 && (
                <span className="text-xs bg-emerald-50 text-emerald-700 px-2 py-1 rounded-full flex items-center gap-1">
                  <Clock className="w-3 h-3" /> {cart.estimated_eta_minutes}m
                </span>
              )}
            </div>

            {cart.items.length === 0 ? (
              <div className="text-sm text-slate-400 py-6 text-center flex flex-col items-center gap-2">
                <Utensils className="w-6 h-6 text-slate-300" />
                Cart is empty. Ask Genie to add dishes!
              </div>
            ) : (
              <div className="space-y-3">
                {cart.items.map((item) => (
                  <div key={item.dish_id} className="flex items-center justify-between text-sm border-b border-slate-100 pb-2">
                    <div>
                      <div className="font-medium text-slate-800">{item.dish_name}</div>
                      <div className="text-xs text-slate-500">₹{item.unit_price} each</div>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => updateQty(item.dish_id, item.quantity - 1)}
                        className="p-1 rounded bg-slate-100 hover:bg-slate-200"
                      >
                        {item.quantity === 1 ? <Trash2 className="w-3 h-3" /> : <Minus className="w-3 h-3" />}
                      </button>
                      <span className="w-5 text-center">{item.quantity}</span>
                      <button
                        onClick={() => updateQty(item.dish_id, item.quantity + 1)}
                        className="p-1 rounded bg-slate-100 hover:bg-slate-200"
                      >
                        <Plus className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                ))}

                <div className="pt-2 space-y-1 text-sm">
                  <div className="flex justify-between text-slate-500">
                    <span>Subtotal</span>
                    <span>₹{cart.subtotal}</span>
                  </div>
                  <div className="flex justify-between text-slate-500">
                    <span>Delivery Fee</span>
                    <span>₹{cart.delivery_fee}</span>
                  </div>
                  <div className="flex justify-between font-bold text-slate-900 pt-1 border-t border-slate-100">
                    <span>Total</span>
                    <span>₹{cart.total}</span>
                  </div>
                </div>

                {!confirmationId ? (
                  <button
                    onClick={handlePreviewOrder}
                    className="w-full mt-3 bg-slate-900 hover:bg-slate-800 text-white py-2.5 rounded-xl text-sm font-medium"
                  >
                    Preview Order
                  </button>
                ) : (
                  <div className="mt-3 p-3 bg-amber-50 border border-amber-200 rounded-xl space-y-2">
                    <div className="text-xs text-amber-800 font-medium">
                      Confirmation ID: <span className="font-mono">{confirmationId.slice(0, 16)}...</span>
                    </div>
                    <button
                      onClick={handlePlaceOrder}
                      className="w-full bg-emerald-600 hover:bg-emerald-700 text-white py-2 rounded-lg text-sm font-medium"
                    >
                      Confirm & Place Order (₹{cart.total})
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>

          {activeOrder && (
            <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold text-slate-900 flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                  Order #{activeOrder.id}
                </h3>
                <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-orange-100 text-orange-700">
                  {activeOrder.status}
                </span>
              </div>
              <div className="space-y-2 text-xs text-slate-600">
                {activeOrder.history.map((h, i) => (
                  <div key={i} className="flex items-center gap-2">
                    <span className="w-2 h-2 rounded-full bg-emerald-500" />
                    <span className="font-medium">{h.status}:</span>
                    <span>{h.note}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </aside>
      </main>
    </div>
  );
}
