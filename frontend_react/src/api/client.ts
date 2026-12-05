const TOKEN_KEY = "nutricircle_token";

export function getStoredToken(): string {
  return localStorage.getItem(TOKEN_KEY) || "";
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function apiRequest<T = unknown>(
  path: string,
  opts: { method?: string; body?: unknown; auth?: boolean } = {}
): Promise<T> {
  const { method = "GET", body, auth = true } = opts;
  const headers: Record<string, string> = {};
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (auth) {
    const token = getStoredToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;
  }
  const resp = await fetch(path, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const text = await resp.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!resp.ok) {
    const obj = (typeof data === "object" && data !== null ? data : {}) as { detail?: string; error?: string };
    const detail = obj.detail || obj.error || (typeof data === "string" ? data : `HTTP ${resp.status}`);
    throw new ApiError(String(detail), resp.status);
  }
  return data as T;
}

export const api = {
  getHealth: () => apiRequest("/health", { auth: false }),
  bootstrapDemo: () => apiRequest<{ access_token: string }>("/demo/bootstrap", { method: "POST", auth: false }),
  listDemoPersonas: () => apiRequest<{ personas: import("../types").DemoPersona[]; is_synthetic: boolean }>("/demo/personas", { auth: false }),
  switchDemoPersona: (email: string) =>
    apiRequest<{ access_token: string; email: string; full_name: string; campus: string }>(
      "/demo/switch-persona",
      { method: "POST", body: { email }, auth: false }
    ),

  register: (payload: { email: string; full_name: string; password: string; campus: string }) =>
    apiRequest<{ access_token: string }>("/auth/register", { method: "POST", body: { ...payload, role: "student" }, auth: false }),
  login: (payload: { email: string; password: string }) =>
    apiRequest<{ access_token: string }>("/auth/login", { method: "POST", body: payload, auth: false }),
  logout: () => apiRequest("/auth/logout", { method: "POST" }).catch(() => null),

  getMe: () => apiRequest<import("../types").UserMe>("/users/me"),
  updatePreferences: (payload: Record<string, unknown>) =>
    apiRequest<import("../types").UserMe>("/users/preferences", { method: "PUT", body: payload }),
  getDirectory: () => apiRequest<{ members: Array<{ user_id: string; id?: string; full_name: string; campus: string; role?: string }> }>("/users/directory"),

  recommendFood: (payload: Record<string, unknown> = {}) =>
    apiRequest<import("../types").NutritionResponse>("/nutrition/recommend", { method: "POST", body: payload }),
  compareDishes: (itemIds: string[]) =>
    apiRequest<{ items: Array<Record<string, unknown>>; best_protein_value?: Record<string, unknown> | null }>("/nutrition/compare", {
      method: "POST",
      body: { item_ids: itemIds },
    }),
  getMealPlan: (dailyBudget: number) =>
    apiRequest<{ meals: Array<Record<string, unknown>>; daily_totals: Record<string, unknown> }>("/nutrition/meal-plan", {
      method: "POST",
      body: { daily_budget_inr: dailyBudget },
    }),
  logFeedback: (itemId: string, eventType: "ordered" | "thumbs_up" | "cart_add" | "click" | "view", rating?: number) =>
    apiRequest("/nutrition/feedback", { method: "POST", body: { item_id: itemId, event_type: eventType, rating } }),

  getCircles: () =>
    apiRequest<{
      recommended_circles: import("../types").CircleMatch[];
      privacy_notice: string;
    }>("/circles"),
  getPeers: () =>
    apiRequest<{ recommended_peers: Array<Record<string, unknown>> }>("/circles/peers"),
  joinCircle: (circleId: string) =>
    apiRequest(`/circles/${circleId}/join`, { method: "POST" }),
  getMessages: (circleId: string) =>
    apiRequest<{ messages: import("../types").CircleMessage[] }>(`/circles/${circleId}/messages`),
  postMessage: (circleId: string, content: string) =>
    apiRequest(`/circles/${circleId}/messages`, { method: "POST", body: { content } }),
  getCircleSummary: (circleId: string) =>
    apiRequest<{
      summary: string;
      key_points?: string[];
      active_polls?: number;
      ai_source?: string;
    }>(`/circles/${circleId}/summary`),
  suggestPolls: (circleId: string, mealSlot = "lunch", budgetInr = 150) =>
    apiRequest<{
      suggested_polls: Array<{ question: string; options: string[] }>;
      ai_source?: string;
      requires_user_approval?: boolean;
    }>(`/circles/${circleId}/suggest-polls`, {
      method: "POST",
      body: { meal_slot: mealSlot, budget_inr: budgetInr },
    }),
  createPoll: (circleId: string, payload: { question: string; options: string[]; allow_vote_change: boolean }) =>
    apiRequest(`/circles/${circleId}/polls`, { method: "POST", body: payload }),
  listPolls: (circleId: string) =>
    apiRequest<{ polls: import("../types").CirclePoll[] }>(`/circles/${circleId}/polls`),
  votePoll: (pollId: string, optionId: string) =>
    apiRequest(`/polls/${pollId}/vote`, { method: "POST", body: { option_id: optionId } }),

  listGroupOrders: () =>
    apiRequest<{ group_orders: import("../types").GroupOrder[] }>("/group-orders"),
  createGroupOrder: (payload: { restaurant_id: string; delivery_address: string; circle_id?: string | null }) =>
    apiRequest<import("../types").GroupOrder>("/group-orders", { method: "POST", body: payload }),
  getGroupOrder: (orderId: string) =>
    apiRequest<import("../types").GroupOrder>(`/group-orders/${orderId}`),
  inviteToGroupOrder: (orderId: string, userId: string) =>
    apiRequest<import("../types").GroupOrder>(`/group-orders/${orderId}/invite`, { method: "POST", body: { user_id: userId } }),
  joinByInviteCode: (inviteCode: string) =>
    apiRequest<import("../types").GroupOrder>(`/group-orders/join/${encodeURIComponent(inviteCode)}`, { method: "POST" }),
  addGroupItem: (orderId: string, itemId: string, quantity: number) =>
    apiRequest<import("../types").GroupOrder>(`/group-orders/${orderId}/items`, { method: "POST", body: { item_id: itemId, quantity } }),
  toggleReady: (orderId: string, ready: boolean) =>
    apiRequest<import("../types").GroupOrder>(`/group-orders/${orderId}/ready`, { method: "POST", body: { ready } }),
  toggleSettle: (orderId: string, settled: boolean) =>
    apiRequest<import("../types").GroupOrder>(`/group-orders/${orderId}/settle`, { method: "POST", body: { settled } }),
  confirmGroupOrder: (orderId: string, payload: { explicit_confirmation: boolean; offer_code?: string; idempotency_key: string }) =>
    apiRequest<import("../types").GroupOrder>(`/group-orders/${orderId}/confirm`, { method: "POST", body: payload }),

  listEvents: () => apiRequest<{ events: import("../types").CampusEvent[] }>("/events?include_proposed=true"),
  joinEvent: (eventId: string) => apiRequest(`/events/${eventId}/join`, { method: "POST" }),
  verifyEvent: (eventId: string, status: "verified" | "rejected") =>
    apiRequest(`/events/${eventId}/verify`, { method: "POST", body: { verification_status: status } }),
  extractEventPoster: (posterText: string, campus: string) =>
    apiRequest<{ extracted_event: Record<string, unknown>; verification_status: string; ai_source?: string }>(
      "/events/extract-poster",
      { method: "POST", body: { poster_text: posterText, campus } }
    ),
  createEvent: (payload: Record<string, unknown>) =>
    apiRequest("/events", { method: "POST", body: payload }),
  forecastDemand: (payload: Record<string, unknown>) =>
    apiRequest<import("../types").ForecastResult>("/forecast/demand", { method: "POST", body: payload }),

  getRewards: () =>
    apiRequest<{
      total_points?: number;
      points?: number;
      tier?: string;
      healthy_streak_days?: number;
      badges?: string[];
      ledger?: Array<{ ledger_reference?: string; id?: string; activity: string; points: number; reason?: string; description?: string; created_at: string }>;
    }>("/rewards/me"),
  getLeaderboard: () =>
    apiRequest<{ leaderboard: Array<{ user_id: string; full_name: string; campus: string; total_points?: number; points?: number }> }>("/rewards/leaderboard"),
  getCampusLeaderboard: () =>
    apiRequest<{ campus_leaderboard: Array<{ campus: string; total_points: number; student_count: number }> }>("/rewards/campus-leaderboard"),
  orchestrate: (message: string, context: Record<string, unknown> = {}) =>
    apiRequest<{
      intent: string;
      response?: string;
      response_text?: string;
      ai_source?: string;
      ai_latency_ms?: number;
      data?: Record<string, unknown>;
    }>("/ai/orchestrate", { method: "POST", body: { message, context } }),
  getMlEvaluation: () => apiRequest<Record<string, unknown>>("/ml/evaluation"),

  connectCircleWs(circleId: string, onMessage: (msg: Record<string, unknown>) => void): WebSocket {
    const token = getStoredToken();
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${proto}//${window.location.host}/ws/circles/${circleId}?token=${encodeURIComponent(token)}`;
    const ws = new WebSocket(url);
    ws.onmessage = (evt) => {
      try {
        onMessage(JSON.parse(evt.data));
      } catch {
        // Ignore malformed websocket frames
      }
    };
    return ws;
  },
};
