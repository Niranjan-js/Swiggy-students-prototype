/**
 * Typed REST & WebSocket API Client for Swiggy NutriCircle AI Backend
 */

const TOKEN_KEY = "nutricircle_jwt";

export function getStoredToken() {
  return localStorage.getItem(TOKEN_KEY) || "";
}

export function setStoredToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function apiRequest(path, { method = "GET", body = null, auth = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth) {
    const token = getStoredToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  const resp = await fetch(path, {
    method,
    headers,
    body: body !== null ? JSON.stringify(body) : undefined,
  });
  const text = await resp.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!resp.ok) {
    const errMsg = data?.detail || `HTTP ${resp.status}`;
    const err = new Error(typeof errMsg === "string" ? errMsg : JSON.stringify(errMsg));
    err.status = resp.status;
    throw err;
  }
  return data;
}

export const api = {
  bootstrapDemo: () => apiRequest("/demo/bootstrap", { method: "POST", auth: false }),
  register: (payload) => apiRequest("/auth/register", { method: "POST", body: payload, auth: false }),
  login: (payload) => apiRequest("/auth/login", { method: "POST", body: payload, auth: false }),
  logout: () => apiRequest("/auth/logout", { method: "POST" }),

  getMe: () => apiRequest("/users/me"),
  updatePreferences: (payload) => apiRequest("/users/preferences", { method: "PUT", body: payload }),
  exportMyData: () => apiRequest("/users/me/export"),
  getDirectory: () => apiRequest("/users/directory"),

  recommendFood: (payload = {}) => apiRequest("/nutrition/recommend", { method: "POST", body: payload }),
  compareDishes: (itemIds) => apiRequest("/nutrition/compare", { method: "POST", body: { item_ids: itemIds } }),
  getMealPlan: (dailyBudgetInr = 320) =>
    apiRequest("/nutrition/meal-plan", { method: "POST", body: { daily_budget_inr: dailyBudgetInr } }),
  logMealFeedback: (payload) => apiRequest("/nutrition/feedback", { method: "POST", body: payload }),

  discoverCircles: () => apiRequest("/circles"),
  discoverPeers: () => apiRequest("/circles/peers"),
  joinCircle: (circleId) => apiRequest(`/circles/${circleId}/join`, { method: "POST" }),
  getMessages: (circleId) => apiRequest(`/circles/${circleId}/messages`),
  postMessage: (circleId, content) =>
    apiRequest(`/circles/${circleId}/messages`, { method: "POST", body: { content } }),
  getCircleSummary: (circleId) => apiRequest(`/circles/${circleId}/summary`),
  getPolls: (circleId) => apiRequest(`/circles/${circleId}/polls`),
  createPoll: (circleId, payload) => apiRequest(`/circles/${circleId}/polls`, { method: "POST", body: payload }),
  votePoll: (pollId, optionId) => apiRequest(`/polls/${pollId}/vote`, { method: "POST", body: { option_id: optionId } }),
  closePoll: (pollId) => apiRequest(`/polls/${pollId}/close`, { method: "POST" }),

  listGroupOrders: () => apiRequest("/group-orders"),
  createGroupOrder: (payload) => apiRequest("/group-orders", { method: "POST", body: payload }),
  inviteToGroupOrder: (orderId, userId) =>
    apiRequest(`/group-orders/${orderId}/invite`, { method: "POST", body: { user_id: userId } }),
  addGroupOrderItem: (orderId, itemId, quantity = 1) =>
    apiRequest(`/group-orders/${orderId}/items`, { method: "POST", body: { item_id: itemId, quantity } }),
  removeGroupOrderItem: (orderId, itemRowId) =>
    apiRequest(`/group-orders/${orderId}/items/${itemRowId}`, { method: "DELETE" }),
  togglePaymentReady: (orderId, ready) =>
    apiRequest(`/group-orders/${orderId}/ready`, { method: "POST", body: { ready } }),
  togglePaymentSettled: (orderId, settled) =>
    apiRequest(`/group-orders/${orderId}/settle`, { method: "POST", body: { settled } }),
  joinByInviteCode: (inviteCode) =>
    apiRequest(`/group-orders/join/${encodeURIComponent(inviteCode)}`, { method: "POST" }),
  cancelGroupOrder: (orderId) => apiRequest(`/group-orders/${orderId}/cancel`, { method: "POST" }),
  confirmGroupOrder: (orderId, payload) =>
    apiRequest(`/group-orders/${orderId}/confirm`, { method: "POST", body: payload }),
  splitCompatible: (payload) => apiRequest("/group-orders/split-compatible", { method: "POST", body: payload }),
  trackOrder: (orderId) => apiRequest(`/swiggy/orders/${orderId}`),

  listEvents: () => apiRequest("/events?include_proposed=true"),
  createEvent: (payload) => apiRequest("/events", { method: "POST", body: payload }),
  joinEvent: (eventId) => apiRequest(`/events/${eventId}/join`, { method: "POST" }),
  verifyEvent: (eventId, status) =>
    apiRequest(`/events/${eventId}/verify`, { method: "POST", body: { verification_status: status } }),
  getEventIntelligence: (eventId) => apiRequest(`/events/${eventId}/intelligence`),

  getRewards: () => apiRequest("/rewards/me"),
  getLeaderboard: () => apiRequest("/rewards/leaderboard"),
  getCampusLeaderboard: () => apiRequest("/rewards/campus-leaderboard"),
  extractEventPoster: (posterText, campus) =>
    apiRequest("/events/extract-poster", { method: "POST", body: { poster_text: posterText, campus } }),
  forecastDemand: (payload) => apiRequest("/forecast/demand", { method: "POST", body: payload }),
  searchSwiggy: (payload) => apiRequest("/swiggy/search", { method: "POST", body: payload }),
  orchestrate: (message, context = {}) =>
    apiRequest("/ai/orchestrate", { method: "POST", body: { message, context } }),
  getMlEvaluation: () => apiRequest("/ml/evaluation"),
  listDemoPersonas: () => apiRequest("/demo/personas"),
  switchDemoPersona: (email) =>
    apiRequest("/demo/switch-persona", { method: "POST", body: { email } }),

  connectCircleWs(circleId, onMessage) {
    const token = getStoredToken();
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${proto}//${window.location.host}/ws/circles/${circleId}?token=${encodeURIComponent(token)}`;
    const ws = new WebSocket(url);
    ws.onmessage = (evt) => {
      try {
        onMessage(JSON.parse(evt.data));
      } catch {
        // ignore malformed frames
      }
    };
    return ws;
  },
};
