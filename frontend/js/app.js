/**
 * Swiggy NutriCircle AI — Production Web & Mobile Application
 * Self-contained Stitch Design System implementation with local SVG icons/artwork,
 * real-time WebSockets, ML nutrition/matching/forecasting, and order celebration cheers.
 */

import { api, getStoredToken, setStoredToken } from "/static/js/api.js";
import {
  cheerState,
  showCheerToast,
  triggerMilestoneCheer,
  triggerOrderCelebration,
} from "/static/js/celebrations.js";
import { icon } from "/static/js/icons.js";

const ASSETS = {
  avatar: "/static/assets/avatar-arun.svg",
  dish1: "/static/assets/dish-paneer-bowl.svg",
  dish2: "/static/assets/dish-tofu-bowl.svg",
  dish3: "/static/assets/dish-biryani-thali.svg",
  fest: "/static/assets/campusfest-banner.svg",
};

function dishImageFor(item, idx) {
  const name = (item?.name || "").toLowerCase();
  if (name.includes("biryani") || name.includes("thali") || name.includes("rajma")) return ASSETS.dish3;
  if (name.includes("tofu") || name.includes("soya") || name.includes("sprout") || name.includes("quinoa")) return ASSETS.dish2;
  if (name.includes("paneer") || name.includes("chicken")) return ASSETS.dish1;
  return [ASSETS.dish1, ASSETS.dish2, ASSETS.dish3][idx % 3];
}

function esc(val) {
  const decoded = String(val ?? "")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#x27;/gi, "'")
    .replace(/&#39;/g, "'");
  return decoded
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

const state = {
  route: "dashboard",
  authMode: "login",
  authError: "",
  loading: true,
  user: null,
  nutrition: null,
  comparison: null,
  compareIds: [],
  mealPlan: null,
  showPrefEditor: false,
  circlesData: null,
  peersData: null,
  activeCircleId: "circle_veggie",
  messages: [],
  polls: [],
  circleSummary: null,
  ws: null,
  groupOrders: [],
  activeGroupOrderId: null,
  directory: [],
  swiggyMenu: [],
  selectedOfferCode: "CAMPUSGROUP10",
  events: [],
  forecast: null,
  forecastParams: { day_of_week: 5, hour: 13, meal_slot: "lunch", event_flag: true, festival_flag: true, rain_flag: false },
  rewards: null,
  leaderboard: [],
  mlEval: null,
  aiReply: null,
  notifications: [],
  showNotifications: false,
  muted: false,
};

function addNotification(title, subtitle = "") {
  state.notifications.unshift({ title, subtitle, time: "Just now" });
  state.notifications = state.notifications.slice(0, 8);
}

function activeGroupOrder() {
  if (!state.groupOrders.length) return null;
  if (state.activeGroupOrderId) {
    const found = state.groupOrders.find((g) => g.group_id === state.activeGroupOrderId);
    if (found) return found;
  }
  const draft = state.groupOrders.find((g) => g.status === "draft");
  return draft || state.groupOrders[0];
}

function connectCircleWebSocket(circleId) {
  if (state.ws) {
    try {
      state.ws.close();
    } catch {
      // ignore
    }
    state.ws = null;
  }
  if (!getStoredToken() || !circleId) return;
  const joined = (state.circlesData?.recommended_circles || []).some((c) => c.circle_id === circleId && c.is_joined);
  if (!joined) return;

  try {
    state.ws = api.connectCircleWs(circleId, (pkt) => {
      if (pkt.type === "chat_message" && pkt.data) {
        if (!state.messages.some((m) => m.id === pkt.data.id)) {
          state.messages.push(pkt.data);
          if (state.route === "circles") render();
        }
      } else if ((pkt.type === "poll_updated" || pkt.type === "poll_created" || pkt.type === "poll_closed") && pkt.data) {
        const idx = state.polls.findIndex((p) => p.poll_id === pkt.data.poll_id);
        if (idx >= 0) state.polls[idx] = pkt.data;
        else state.polls.unshift(pkt.data);
        if (state.route === "circles") render();
      } else if (pkt.type === "group_order_confirmed" && pkt.data) {
        addNotification(pkt.data.headline || "Group order confirmed!", pkt.data.message || "");
        showCheerToast({
          title: pkt.data.headline || "Group Order Confirmed!",
          subtitle: pkt.data.message || "Your circle just placed an order together!",
          tone: "orange",
          icon: "celebration",
        });
      }
    });
    state.ws.onerror = () => {
      // graceful fallback if WebSocket blocked
    };
  } catch {
    // ignore WS startup errors
  }
}

async function loadCircleRoom(circleId) {
  state.activeCircleId = circleId;
  const circleObj = (state.circlesData?.recommended_circles || []).find((c) => c.circle_id === circleId);
  if (!circleObj?.is_joined) {
    state.messages = [];
    state.polls = [];
    state.circleSummary = null;
    return;
  }
  const [msgsRes, pollsRes] = await Promise.all([api.getMessages(circleId), api.getPolls(circleId)]);
  state.messages = msgsRes.messages || [];
  state.polls = pollsRes.polls || [];
  connectCircleWebSocket(circleId);
}

async function refreshAllData() {
  state.loading = true;
  render();
  try {
    const [
      user,
      nutrition,
      mealPlan,
      circlesData,
      peersData,
      groupRes,
      eventsRes,
      rewards,
      lbRes,
      swiggyRes,
      forecastRes,
      dirRes,
      mlEval,
    ] = await Promise.all([
      api.getMe(),
      api.recommendFood({ top_k: 6 }),
      api.getMealPlan(350),
      api.discoverCircles(),
      api.discoverPeers().catch(() => ({ recommended_peers: [] })),
      api.listGroupOrders(),
      api.listEvents(),
      api.getRewards(),
      api.getLeaderboard(),
      api.searchSwiggy({}),
      api.forecastDemand(state.forecastParams),
      api.getDirectory().catch(() => ({ members: [] })),
      api.getMlEvaluation().catch(() => null),
    ]);

    state.user = user;
    state.nutrition = nutrition;
    state.mealPlan = mealPlan;
    state.circlesData = circlesData;
    state.peersData = peersData;
    state.groupOrders = groupRes.group_orders || [];
    state.events = eventsRes.events || [];
    state.rewards = rewards;
    state.leaderboard = lbRes.leaderboard || [];
    state.swiggyMenu = swiggyRes.menu_results || swiggyRes.menu_items || [];
    state.mcpMode = swiggyRes.mode || "local_sandbox";
    state.forecast = forecastRes;
    state.directory = dirRes.members || [];
    state.mlEval = mlEval;
    state.authError = "";

    const recs = nutrition?.recommendations || [];
    if (recs.length >= 2 && state.compareIds.length < 2) {
      state.compareIds = [recs[0].item_id, recs[1].item_id];
    }
    if (state.compareIds.length >= 2) {
      state.comparison = await api.compareDishes(state.compareIds);
    }

    const joinedCircle = (circlesData?.recommended_circles || []).find((c) => c.is_joined);
    if (joinedCircle) {
      if (!circlesData.recommended_circles.some((c) => c.circle_id === state.activeCircleId && c.is_joined)) {
        state.activeCircleId = joinedCircle.circle_id;
      }
      await loadCircleRoom(state.activeCircleId);
    }
  } catch (err) {
    if (err.status === 401) {
      setStoredToken("");
      state.user = null;
    } else {
      showCheerToast({ title: "Could not refresh workspace", subtitle: err.message, tone: "error", icon: "error" });
    }
  } finally {
    state.loading = false;
    render();
  }
}

async function handleAddDishToGroup(itemId) {
  try {
    let targetOrder = activeGroupOrder();
    const itemObj =
      state.swiggyMenu.find((m) => m.item_id === itemId) ||
      (state.nutrition?.recommendations || []).find((r) => r.item_id === itemId);

    if (!targetOrder || targetOrder.status !== "draft") {
      if (!itemObj) throw new Error("Item details unavailable");
      targetOrder = await api.createGroupOrder({
        restaurant_id: itemObj.restaurant_id,
        delivery_address: `North Hostel Gate, ${state.user.campus}`,
        circle_id: state.activeCircleId,
      });
      state.activeGroupOrderId = targetOrder.group_id;
    }

    if (itemObj && targetOrder.restaurant_id !== itemObj.restaurant_id) {
      const newOrder = await api.createGroupOrder({
        restaurant_id: itemObj.restaurant_id,
        delivery_address: targetOrder.delivery_address,
        circle_id: state.activeCircleId,
      });
      targetOrder = newOrder;
      state.activeGroupOrderId = newOrder.group_id;
      showCheerToast({
        title: `Started compatible cart at ${newOrder.restaurant}`,
        subtitle: "Swiggy requires one restaurant per order cart.",
        tone: "orange",
        icon: "storefront",
      });
    }

    const updated = await api.addGroupOrderItem(targetOrder.group_id, itemId, 1);
    const goRes = await api.listGroupOrders();
    state.groupOrders = goRes.group_orders || [];
    state.activeGroupOrderId = updated.group_id;
    triggerMilestoneCheer("Added to Group Order!", `${itemObj?.name || "Meal"} added safely.`);
    render();
  } catch (err) {
    showCheerToast({ title: "Could not add dish", subtitle: err.message, tone: "error", icon: "warning" });
  }
}

// ---------------------------------------------------------------------------
// Screens
// ---------------------------------------------------------------------------

function renderAuthScreen() {
  const isLogin = state.authMode === "login";
  return `
    <div class="min-h-screen bg-surface flex flex-col justify-center items-center p-4 lg:p-8">
      <div class="w-full max-w-5xl grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
        <div class="lg:col-span-6 flex flex-col gap-6">
          <div class="flex items-center gap-3">
            <div class="w-12 h-12 rounded-md bg-primary flex items-center justify-center text-on-primary">
              ${icon("nutrition", "w-7 h-7")}
            </div>
            <div>
              <p class="font-headline text-headline-md text-on-surface">Swiggy NutriCircle AI</p>
              <p class="font-body text-body-sm text-on-surface-variant">AI Campus Ecosystem</p>
            </div>
          </div>

          <h1 class="font-headline text-display-lg-mobile lg:text-display-lg text-on-surface">
            Nutrition-aware campus ordering, together.
          </h1>
          <p class="font-body text-body-lg text-on-surface-variant">
            Discover meals tailored to your protein and calorie goals, join food circles without exposing private allergies, vote in lunch polls, and split group discounts seamlessly.
          </p>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div class="rounded-lg bg-primary-soft border border-outline-variant p-4">
              <p class="font-label text-label-md text-on-primary-soft">Hard Allergy Protection</p>
              <p class="font-body text-body-sm text-on-primary-soft mt-1">Excludes allergens and unverified ingredients before meal ranking.</p>
            </div>
            <div class="rounded-lg bg-secondary-soft border border-outline-variant p-4">
              <p class="font-label text-label-md text-on-secondary-soft">Swiggy Food MCP</p>
              <p class="font-body text-body-sm text-on-secondary-soft mt-1">Real-time menu discovery, group split math, and order tracking.</p>
            </div>
          </div>
        </div>

        <div class="lg:col-span-6 rounded-xl bg-surface-container-lowest border border-outline-variant p-6 lg:p-8 flex flex-col gap-5">
          <div class="flex gap-2 p-1 rounded-full bg-surface-container-low">
            <button id="tab-login" type="button" class="flex-1 py-2 rounded-full font-label text-label-md transition-colors ${isLogin ? "bg-primary text-on-primary" : "text-on-surface-variant"}">Sign In</button>
            <button id="tab-register" type="button" class="flex-1 py-2 rounded-full font-label text-label-md transition-colors ${!isLogin ? "bg-primary text-on-primary" : "text-on-surface-variant"}">Create Account</button>
          </div>

          ${
            state.authError
              ? `<div class="rounded-md bg-error-container border border-error px-4 py-2.5 font-body text-body-sm text-on-error-container">${esc(state.authError)}</div>`
              : ""
          }

          <form id="auth-form" class="flex flex-col gap-4">
            ${
              !isLogin
                ? `
              <div>
                <label class="block font-label text-label-md text-on-surface mb-1">Full Name</label>
                <input name="full_name" required minlength="2" placeholder="Arun Sharma" class="w-full" />
              </div>
              <div>
                <label class="block font-label text-label-md text-on-surface mb-1">Campus</label>
                <input name="campus" required value="IIT North Campus" class="w-full" />
              </div>
            `
                : ""
            }
            <div>
              <label class="block font-label text-label-md text-on-surface mb-1">Campus Email</label>
              <input name="email" type="email" required placeholder="arun@campus.edu" class="w-full" />
            </div>
            <div>
              <label class="block font-label text-label-md text-on-surface mb-1">Password</label>
              <input name="password" type="password" required minlength="8" placeholder="Min 8 characters" class="w-full" />
            </div>
            <button type="submit" class="w-full py-3 rounded-full bg-primary text-on-primary font-label text-label-lg hover:bg-primary-container">
              ${isLogin ? "Sign In" : "Create Student Account"}
            </button>
          </form>

          <div class="pt-3 border-t border-outline-variant flex flex-col gap-2">
            <button id="demo-launch-btn" type="button" class="w-full py-2.5 px-4 rounded-full bg-secondary-soft text-on-secondary-soft border border-secondary font-label text-label-md hover:opacity-90 flex items-center justify-center gap-2">
              ${icon("person", "w-4 h-4 text-secondary")}
              <span>Continue as Arun Sharma (Campus Profile)</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderDashboard() {
  const user = state.user;
  const recs = (state.nutrition?.recommendations || []).slice(0, 3);
  const circles = (state.circlesData?.recommended_circles || []).slice(0, 2);
  const go = activeGroupOrder();
  const verifiedEvents = state.events.filter((e) => e.is_verified);
  const featuredEv = verifiedEvents[0] || state.events[0];
  const totals = state.mealPlan?.daily_totals || { total_protein_g: 0, total_calories: 0, total_price_inr: 0 };
  const budgetCap = Math.round(user.budget_max || 150);
  const topRec = recs[0];
  const leaderPoll = state.polls[0]?.leading_choice;

  return `
    <!-- Row 1: Nutrition Summary + AI Orchestrator Prompt -->
    <section class="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
      <div class="lg:col-span-8 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
        <div class="flex items-center justify-between gap-gutter-md">
          <div>
            <h2 class="font-headline text-title-lg text-on-surface">Today's Nutrition Summary</h2>
            <p class="font-body text-body-sm text-on-surface-variant">${esc(user.protein_preference)} protein ${esc(user.diet_type)} goal • Verified &amp; estimated menu tracking</p>
          </div>
          <button data-nav="nutrition" type="button" class="font-label text-label-md text-primary hover:underline">Open Meal Planner</button>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-gutter-md flex-1">
          <div class="rounded-md bg-primary-soft p-gutter-md flex flex-col justify-between gap-gutter-xs">
            <div class="flex flex-col gap-gutter-xs">
              <span class="font-label text-label-sm text-on-primary-soft">Protein Intake</span>
              <span class="font-mono text-headline-md text-primary tabular-nums">${esc(totals.total_protein_g)}g / 80g</span>
              <span class="font-body text-body-sm text-on-primary-soft">${Math.max(0, Math.round(80 - Number(totals.total_protein_g)))}g left for daily target</span>
            </div>
            <div class="w-full h-2 rounded-full bg-surface-container-lowest overflow-hidden mt-2">
              <div class="h-full bg-primary rounded-full" style="width: ${Math.min(100, Math.round((Number(totals.total_protein_g || 0) / 80) * 100))}%"></div>
            </div>
          </div>
          <div class="rounded-md bg-surface-container-low p-gutter-md flex flex-col justify-between gap-gutter-xs">
            <div class="flex flex-col gap-gutter-xs">
              <span class="font-label text-label-sm text-on-surface-variant">Energy Balance</span>
              <span class="font-mono text-headline-md text-on-surface tabular-nums">${Number(totals.total_calories).toLocaleString()} kcal</span>
              <span class="font-body text-body-sm text-on-surface-variant">Of ${Number(user.daily_calorie_target || 2000).toLocaleString()} kcal target</span>
            </div>
            <div class="w-full h-2 rounded-full bg-surface-container-highest overflow-hidden mt-2">
              <div class="h-full bg-primary rounded-full" style="width: ${Math.min(100, Math.round((Number(totals.total_calories || 0) / Number(user.daily_calorie_target || 2000)) * 100))}%"></div>
            </div>
          </div>
          <div class="rounded-md bg-secondary-soft p-gutter-md flex flex-col justify-between gap-gutter-xs">
            <div class="flex flex-col gap-gutter-xs">
              <span class="font-label text-label-sm text-on-secondary-soft">Lunch Budget</span>
              <span class="font-mono text-headline-md text-secondary tabular-nums">₹${topRec ? Math.round(topRec.price_inr) : 0} / ₹${budgetCap}</span>
              <span class="font-body text-body-sm text-on-secondary-soft">${go && go.discount > 0 ? `₹${Math.round(go.discount)} saved via circle` : "Group discount eligible"}</span>
            </div>
            <div class="w-full h-2 rounded-full bg-surface-container-lowest overflow-hidden mt-2">
              <div class="h-full bg-secondary rounded-full" style="width: ${Math.min(100, Math.round(((topRec ? Number(topRec.price_inr) : 0) / Math.max(1, budgetCap)) * 100))}%"></div>
            </div>
          </div>
        </div>
        <div class="flex flex-wrap items-center justify-between gap-gutter-sm pt-2 border-t border-outline-variant text-body-sm text-on-surface-variant">
          <span>3-meal daily plan: <strong class="text-on-surface font-mono">₹${Math.round(totals.total_price_inr || 0)}</strong> total • All allergens blocked</span>
          <span class="font-label text-label-sm text-primary">${Math.min(100, Math.round((Number(totals.total_protein_g || 0) / 80) * 100))}% daily protein filled</span>
        </div>
      </div>

      <div class="lg:col-span-4 rounded-lg bg-surface-container-low border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
        <div class="flex items-start justify-between gap-gutter-sm">
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <h2 class="font-headline text-title-lg text-on-surface">NutriCircle AI</h2>
              ${(() => {
                const src = state.aiReply?.ai_source || state.nutrition?.ai_source || "fallback";
                const deg = Boolean(state.aiReply?.degraded || state.nutrition?.degraded);
                if (src === "gemini" && !deg) return `<span class="ai-mode-badge ai-mode-badge--live">Gemini</span>`;
                if (deg) return `<span class="ai-mode-badge ai-mode-badge--degraded">Degraded (Fallback)</span>`;
                return `<span class="ai-mode-badge ai-mode-badge--offline">Offline mode</span>`;
              })()}
            </div>
            <p class="font-body text-body-sm text-on-surface-variant">Central orchestrator ready</p>
          </div>
          ${icon("auto_awesome", "w-6 h-6 text-secondary")}
        </div>
        <p class="font-body text-body-md text-on-surface-variant">
          ${
            state.aiReply
              ? esc(state.aiReply.response)
              : topRec
                ? `“${esc(topRec.name)} from ${esc(topRec.restaurant_name)} scores ${Math.round(topRec.score * 100)}% for your ₹${budgetCap} budget${go ? ` and joins ${go.members.length} circle members` : ""}.”`
                : "Ask NutriCircle AI for meal picks, circle matches, or demand forecasts."
          }
        </p>
        <form id="orchestrator-form" class="flex gap-2">
          <input id="orch-input" type="text" placeholder="Ask AI: veg protein under ₹150..." class="flex-1 rounded-full bg-surface-container-lowest px-3 py-1.5 font-body text-body-sm" />
          <button type="submit" class="px-3.5 py-1.5 rounded-full bg-secondary text-on-secondary font-label text-label-sm hover:opacity-90">Ask</button>
        </form>
        <div class="flex flex-wrap gap-gutter-sm">
          <button data-nav="nutrition" type="button" class="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container">
            <span>Compare 2 Dishes</span>
          </button>
          <button data-nav="group" type="button" class="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full bg-surface-container-lowest border border-outline-variant text-on-surface font-label text-label-md hover:bg-surface-container">
            <span>Join Group Cart</span>
          </button>
        </div>
      </div>
    </section>

    <!-- Row 2: Recommended Meals -->
    <section class="flex flex-col gap-gutter-md">
      <div class="flex items-center justify-between">
        <div>
          <h2 class="font-headline text-headline-md text-on-surface">Recommended for Your Lunch</h2>
          <p class="font-body text-body-sm text-on-surface-variant">Ranked by nutrition suitability, ₹${budgetCap} budget, and hard allergen safety</p>
        </div>
        <button data-nav="nutrition" type="button" class="font-label text-label-md text-primary hover:underline">
          See all ${state.nutrition?.total_eligible || recs.length} safe matches
        </button>
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-3 gap-gutter-lg items-stretch">
        ${
          recs.length
            ? recs
                .map((item, idx) => {
                  const isBiryani = item.name.toLowerCase().includes("biryani");
                  return `
          <article class="h-full rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-md flex flex-col justify-between gap-gutter-md">
            <div class="flex flex-col gap-gutter-sm">
              <img src="${dishImageFor(item, idx)}" alt="" class="w-full h-44 object-cover rounded-md bg-surface-container-low" />
              <div class="flex items-start justify-between gap-gutter-sm">
                <div>
                  <h3 class="font-headline text-title-lg text-on-surface">${esc(item.name)}</h3>
                  <p class="font-body text-body-sm text-on-surface-variant">${esc(item.restaurant_name)} • ${esc(item.cuisine)}</p>
                </div>
                <span class="font-mono text-mono-md text-primary tabular-nums">₹${Math.round(item.price_inr)}</span>
              </div>
              <div class="flex flex-wrap gap-gutter-xs">
                <span class="px-2 py-0.5 rounded ${item.nutrition_source === "verified_menu" ? "bg-primary-soft text-on-primary-soft" : "bg-secondary-soft text-on-secondary-soft"} font-label text-label-sm">
                  ${item.nutrition_source === "verified_menu" ? "Verified" : "Estimated"} ${item.protein_g ?? "?"}g Protein
                </span>
                <span class="px-2 py-0.5 rounded bg-surface-container-low text-on-surface-variant font-label text-label-sm tabular-nums">${item.calories ?? "?"} kcal</span>
              </div>
            </div>
            <footer class="pt-gutter-sm border-t border-outline-variant flex items-center justify-between">
              <span class="font-label text-label-md ${isBiryani && leaderPoll ? "text-secondary" : "text-primary"}">
                ${isBiryani && leaderPoll ? `Poll Favorite` : `${Math.round(item.score * 100)}% Match`}
              </span>
              <button data-add-item="${esc(item.item_id)}" type="button" class="px-gutter-md py-2 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container">
                Add to Order
              </button>
            </footer>
          </article>
        `;
                })
                .join("")
            : `<div class="col-span-3 rounded-lg bg-surface-container-low border border-outline-variant p-6 text-center font-body text-body-md text-on-surface-variant">No dishes match all active constraints. Adjust your budget or diet in Nutrition AI.</div>`
        }
      </div>
    </section>

    <!-- Row 3: Your Circles, Group Order Activity, CampusFest -->
    <section class="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
      <div class="lg:col-span-4 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
        <div class="flex items-center justify-between">
          <h2 class="font-headline text-title-lg text-on-surface">Your Circles</h2>
          <button data-nav="circles" type="button" class="font-label text-label-md text-primary hover:underline">Explore</button>
        </div>
        <div class="flex flex-col gap-gutter-sm">
          ${circles
            .map(
              (c) => `
            <div class="rounded-md bg-surface-container-low p-gutter-md flex items-center justify-between">
              <div>
                <p class="font-title text-title-md text-on-surface">${esc(c.name)}</p>
                <p class="font-body text-body-sm text-on-surface-variant">${c.is_joined ? "Joined • Lunch poll live" : `Recommended • Under ₹${Math.round(c.budget_range_inr[1])}`}</p>
              </div>
              <span class="font-mono text-mono-sm text-primary tabular-nums">${Math.round(c.match_score * 100)}%</span>
            </div>
          `,
            )
            .join("")}
        </div>
      </div>

      <div class="lg:col-span-4 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
        <div class="flex items-center justify-between">
          <h2 class="font-headline text-title-lg text-on-surface">Active Group Order</h2>
          <span class="px-2.5 py-1 rounded bg-secondary-soft text-on-secondary-soft font-label text-label-sm tabular-nums">${go ? `${go.members.length} joined` : "Open"}</span>
        </div>
        ${
          go
            ? `
          <div class="flex flex-col gap-gutter-xs">
            <p class="font-title text-title-md text-on-surface">${esc(go.restaurant)} • ${esc(go.status.toUpperCase())}</p>
            <p class="font-body text-body-sm text-on-surface-variant">Subtotal ₹${go.subtotal.toFixed(0)} • Group offer -₹${go.discount.toFixed(0)}</p>
            <p class="font-mono text-headline-md text-primary tabular-nums">Est. ₹${go.final_total.toFixed(0)} total</p>
          </div>
        `
            : `<p class="font-body text-body-sm text-on-surface-variant">Start a group order from any recommended meal or poll winner.</p>`
        }
        <button data-nav="group" type="button" class="inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-2.5 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container">
          <span>${go ? "Review Group Order" : "Start Group Order"}</span>
        </button>
      </div>

      <div class="lg:col-span-4 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
        <div class="flex items-center justify-between">
          <h2 class="font-headline text-title-lg text-on-surface">CampusFest AI</h2>
          <span class="px-2 py-0.5 rounded ${featuredEv?.is_verified ? "bg-primary-soft text-on-primary-soft" : "bg-secondary-soft text-on-secondary-soft"} font-label text-label-sm">
            ${featuredEv ? (featuredEv.is_verified ? "Verified Event" : "Proposed") : "Events"}
          </span>
        </div>
        <div class="flex flex-col gap-gutter-xs">
          <p class="font-title text-title-md text-on-surface">${featuredEv ? esc(featuredEv.title) : "No upcoming campus events"}</p>
          <p class="font-body text-body-sm text-on-surface-variant">${featuredEv ? `${esc(featuredEv.location)} • ${(featuredEv.food_stalls || []).length} food stalls mapped` : "Discover campus festivals"}</p>
          ${leaderPoll ? `<p class="font-body text-body-sm text-secondary">Poll leader: ${esc(leaderPoll.label)} (${leaderPoll.votes} votes)</p>` : ""}
        </div>
        <button data-nav="campusfest" type="button" class="inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-2.5 rounded-full bg-secondary text-on-secondary font-label text-label-md hover:opacity-90">
          <span>Discover Fest Stalls</span>
        </button>
      </div>
    </section>
  `;
}

function renderNutrition() {
  const user = state.user;
  const recs = state.nutrition?.recommendations || [];
  const excluded = state.nutrition?.excluded_items || [];
  const compared = state.comparison?.items || [];
  const bestProtein = state.comparison?.best_protein_value;
  const meals = state.mealPlan?.meals || [];
  const totals = state.mealPlan?.daily_totals || { total_price_inr: 0, total_protein_g: 0, total_calories: 0 };

  return `
    <section class="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
      <div class="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h2 class="font-headline text-title-lg text-on-surface">Active Nutrition &amp; Allergy Profile</h2>
          <p class="font-body text-body-sm text-on-surface-variant">Allergy restrictions are applied as hard filters before ranking menu items</p>
        </div>
        <button id="toggle-pref-editor" type="button" class="px-gutter-md py-2 rounded-full bg-surface-container-low border border-outline-variant font-label text-label-md text-on-surface hover:bg-surface-container">
          ${state.showPrefEditor ? "Close Editor" : "Edit Preferences"}
        </button>
      </div>

      <div class="flex flex-wrap items-center gap-gutter-sm">
        <span class="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full bg-primary-soft border border-primary text-on-primary-soft font-label text-label-md">
          ${icon("check", "w-4 h-4 text-primary")}
          <span class="capitalize">${esc(user.diet_type.replace("_", " "))}</span>
        </span>
        <span class="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full bg-primary-soft border border-primary text-on-primary-soft font-label text-label-md">
          ${icon("check", "w-4 h-4 text-primary")}
          <span class="capitalize">${esc(user.protein_preference)} Protein</span>
        </span>
        <span class="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full bg-secondary-soft border border-secondary text-on-secondary-soft font-label text-label-md">
          ${icon("payments", "w-4 h-4 text-secondary")}
          <span>Budget ≤ ₹${Math.round(user.budget_max)}</span>
        </span>
        ${(user.allergies || [])
          .map(
            (a) => `
          <span class="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full bg-error-container text-on-error-container font-label text-label-md">
            ${icon("shield", "w-4 h-4")}
            <span>No ${esc(a.ingredient)} (Hard Filter)</span>
          </span>
        `,
          )
          .join("")}
      </div>

      ${
        state.showPrefEditor
          ? `
        <form id="pref-form" class="mt-2 pt-4 border-t border-outline-variant grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label class="block font-label text-label-sm text-on-surface-variant mb-1">Diet Type</label>
            <select name="diet_type" class="w-full">
              ${["vegan", "vegetarian", "eggetarian", "non_vegetarian"]
                .map((d) => `<option value="${d}" ${user.diet_type === d ? "selected" : ""}>${d}</option>`)
                .join("")}
            </select>
          </div>
          <div>
            <label class="block font-label text-label-sm text-on-surface-variant mb-1">Max Meal Budget (₹)</label>
            <input name="budget_max" type="number" min="40" max="2000" value="${Math.round(user.budget_max)}" class="w-full font-mono" />
          </div>
          <div>
            <label class="block font-label text-label-sm text-on-surface-variant mb-1">Protein Preference</label>
            <select name="protein_preference" class="w-full">
              ${["standard", "moderate", "higher"]
                .map((p) => `<option value="${p}" ${user.protein_preference === p ? "selected" : ""}>${p}</option>`)
                .join("")}
            </select>
          </div>
          <div>
            <label class="block font-label text-label-sm text-on-surface-variant mb-1">Primary Goal</label>
            <select name="primary_goal" class="w-full">
              ${["balanced", "high_protein", "fitness", "light_meal", "energy", "budget_friendly"]
                .map((g) => `<option value="${g}" ${user.primary_goal === g ? "selected" : ""}>${g}</option>`)
                .join("")}
            </select>
          </div>
          <div class="md:col-span-2">
            <label class="block font-label text-label-sm text-on-surface-variant mb-1">Allergies (comma-separated)</label>
            <input name="allergies" type="text" value="${esc((user.allergies || []).map((a) => a.ingredient).join(", "))}" class="w-full" />
          </div>
          <div class="md:col-span-3 flex justify-end">
            <button type="submit" class="px-6 py-2.5 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container">
              Save &amp; Re-score Meals
            </button>
          </div>
        </form>
      `
          : ""
      }
    </section>

    <section class="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
      <div class="lg:col-span-8 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 class="font-headline text-title-lg text-on-surface">Dish Nutrition Comparison</h2>
            <p class="font-body text-body-sm text-on-surface-variant">
              ${bestProtein ? `Best protein value: ${esc(bestProtein.name)} (${bestProtein.protein_per_100_inr}g per ₹100)` : "Select dishes below to compare"}
            </p>
          </div>
          <span class="font-label text-label-sm text-primary">${compared.length} safe matches compared</span>
        </div>

        <div class="flex flex-wrap gap-2">
          ${recs
            .slice(0, 5)
            .map((r) => {
              const checked = state.compareIds.includes(r.item_id);
              return `<button data-toggle-compare="${esc(r.item_id)}" type="button" class="px-3 py-1 rounded-full border font-label text-label-sm ${checked ? "bg-primary text-on-primary border-primary" : "bg-surface-container-low text-on-surface-variant border-outline-variant"}">${checked ? "✓ " : ""}${esc(r.name)}</button>`;
            })
            .join("")}
        </div>

        <div class="overflow-x-auto">
          <table class="w-full text-left">
            <thead>
              <tr class="border-b border-outline-variant">
                <th class="py-3 font-label text-label-md text-on-surface-variant">Dish</th>
                <th class="py-3 font-label text-label-md text-on-surface-variant">Price</th>
                <th class="py-3 font-label text-label-md text-on-surface-variant">Protein</th>
                <th class="py-3 font-label text-label-md text-on-surface-variant">Calories</th>
                <th class="py-3 font-label text-label-md text-on-surface-variant">Data Source</th>
              </tr>
            </thead>
            <tbody class="divide-y">
              ${compared
                .map(
                  (c) => `
                <tr>
                  <td class="py-3.5 font-title text-title-md text-on-surface">${esc(c.name)}</td>
                  <td class="py-3.5 font-mono text-mono-md text-on-surface tabular-nums">₹${Math.round(c.price_inr)}</td>
                  <td class="py-3.5 font-mono text-mono-md text-primary tabular-nums">${c.protein_g ?? "?"}g</td>
                  <td class="py-3.5 font-mono text-mono-md text-on-surface tabular-nums">${c.calories ?? "?"} kcal</td>
                  <td class="py-3.5">
                    <span class="px-2 py-0.5 rounded ${c.nutrition_source === "verified_menu" ? "bg-primary-soft text-on-primary-soft" : "bg-secondary-soft text-on-secondary-soft"} font-label text-label-sm">
                      ${c.nutrition_source === "verified_menu" ? "Verified" : "Estimated"}
                    </span>
                  </td>
                </tr>
              `,
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>

      <div class="lg:col-span-4 rounded-lg bg-surface-container-low border border-outline-variant p-gutter-lg flex flex-col gap-gutter-sm">
        <div class="flex items-center gap-gutter-xs text-error">
          ${icon("warning", "w-5 h-5")}
          <h2 class="font-headline text-title-lg text-on-surface">Excluded Items (${excluded.length})</h2>
        </div>
        <p class="font-body text-body-sm text-on-surface-variant">Filtered out automatically due to allergies, diet, budget, or missing disclosure:</p>
        <div class="flex flex-col gap-2 max-h-72 overflow-y-auto pr-1">
          ${excluded
            .slice(0, 6)
            .map(
              (ex) => `
            <div class="rounded-md bg-surface-container-lowest border border-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
              <p class="font-title text-title-md text-on-surface">${esc(ex.name)}</p>
              <span class="font-label text-label-sm text-error">${esc(ex.reason)}</span>
            </div>
          `,
            )
            .join("")}
        </div>
      </div>
    </section>

    <section class="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
      <div class="flex items-center justify-between">
        <h2 class="font-headline text-title-lg text-on-surface">Today's Daily Meal Plan</h2>
        <span class="font-mono text-mono-md text-primary tabular-nums">Total: ₹${Math.round(totals.total_price_inr)} • ${totals.total_protein_g}g Protein</span>
      </div>
      <div class="grid grid-cols-1 lg:grid-cols-3 gap-gutter-md">
        ${meals
          .map(
            (m) => `
          <div class="rounded-md ${m.meal_slot === "lunch" ? "bg-primary-soft border border-primary" : "bg-surface-container-low"} p-gutter-md flex flex-col justify-between gap-2">
            <div>
              <span class="font-label text-label-sm ${m.meal_slot === "lunch" ? "text-on-primary-soft" : "text-on-surface-variant"} capitalize">${esc(m.meal_slot)}</span>
              <p class="font-title text-title-md text-on-surface mt-0.5">${esc(m.name)}</p>
              <p class="font-mono text-mono-sm text-primary tabular-nums mt-1">₹${Math.round(m.price_inr)} • ${m.protein_g ?? "?"}g protein • ${m.calories ?? "?"} kcal</p>
            </div>
            <button data-add-item="${esc(m.item_id)}" type="button" class="self-start px-3 py-1 rounded-full bg-surface-container-lowest border border-outline-variant font-label text-label-sm hover:bg-surface-container">
              + Add to Order
            </button>
          </div>
        `,
          )
          .join("")}
      </div>
    </section>
  `;
}

function renderCircles() {
  const circles = state.circlesData?.recommended_circles || [];
  const peers = state.peersData?.recommended_peers || [];
  const activeCircle = circles.find((c) => c.circle_id === state.activeCircleId) || circles[0];
  const poll = state.polls[0];

  return `
    <section class="flex flex-col gap-gutter-md">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="font-headline text-headline-md text-on-surface">Recommended Circles for You</h2>
        <span class="font-label text-label-sm text-on-surface-variant">Privacy Notice: Allergies are never shared publicly</span>
      </div>

      <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-gutter-lg items-stretch">
        ${circles
          .slice(0, 3)
          .map(
            (c) => `
          <article class="h-full rounded-lg bg-surface-container-lowest border ${c.circle_id === state.activeCircleId ? "border-primary ring-1" : "border-outline-variant"} p-gutter-lg flex flex-col justify-between gap-gutter-md">
            <div class="flex flex-col gap-gutter-sm">
              <div class="flex items-center justify-between">
                <span class="px-2.5 py-1 rounded-full bg-primary-soft text-on-primary-soft font-mono text-mono-sm tabular-nums">${Math.round(c.match_score * 100)}% Match</span>
                <span class="font-body text-body-sm text-on-surface-variant tabular-nums">₹${Math.round(c.budget_range_inr[0])}–₹${Math.round(c.budget_range_inr[1])}</span>
              </div>
              <h3 class="font-headline text-title-lg text-on-surface">${esc(c.name)}</h3>
              <p class="font-body text-body-md text-on-surface-variant">${esc(c.description)}</p>
            </div>
            ${
              c.is_joined
                ? `<button data-open-circle="${esc(c.circle_id)}" type="button" class="w-full py-2.5 rounded-full bg-primary-soft text-on-primary-soft border border-primary font-label text-label-md">Joined</button>`
                : `<button data-join-circle="${esc(c.circle_id)}" type="button" class="w-full py-2.5 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container">Join ${esc(c.name)}</button>`
            }
          </article>
        `,
          )
          .join("")}
      </div>
    </section>

    ${
      peers.length
        ? `
      <section class="rounded-lg bg-surface-container-low border border-outline-variant p-gutter-md flex flex-col gap-3">
        <div class="flex items-center justify-between">
          <h3 class="font-headline text-title-md text-on-surface">Compatible Campus Peers</h3>
          <span class="font-label text-label-sm text-primary">Privacy-Safe Public Preferences Only</span>
        </div>
        <div class="flex flex-wrap gap-3">
          ${peers
            .map(
              (p) => `
            <div class="rounded-md bg-surface-container-lowest border border-outline-variant px-4 py-2.5 flex items-center gap-3">
              <div>
                <p class="font-title text-title-md text-on-surface">${esc(p.full_name)}</p>
                <p class="font-body text-body-sm text-on-surface-variant">${esc(p.diet_type)} • ${esc((p.preferred_cuisines || []).join(", "))}</p>
              </div>
              <span class="px-2 py-0.5 rounded-full bg-primary-soft text-primary font-mono text-mono-sm">${Math.round(p.match_score * 100)}%</span>
            </div>
          `,
            )
            .join("")}
        </div>
      </section>
    `
        : ""
    }

    <section class="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
      <div class="lg:col-span-6 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
        <div class="flex flex-col gap-gutter-md">
          <div class="flex items-center justify-between">
            <div>
              <h2 class="font-headline text-title-lg text-on-surface">${esc(activeCircle?.name || "Veggie Circle")} • Lunch Poll</h2>
              <p class="font-body text-body-sm text-on-surface-variant">${poll ? `${poll.total_votes} verified votes` : "Create a meal poll"}</p>
            </div>
            <span class="px-2.5 py-1 rounded bg-secondary-soft text-on-secondary-soft font-label text-label-sm">${poll?.is_closed ? "Closed" : "Live Poll"}</span>
          </div>

          ${
            poll
              ? `
            <div class="flex flex-col gap-gutter-sm">
              ${poll.options
                .map((opt, i) => {
                  const isLeader = i === 0 && opt.votes > 0;
                  return `
                  <button data-vote-poll="${esc(poll.poll_id)}" data-vote-opt="${esc(opt.id)}" ${poll.is_closed ? "disabled" : ""} type="button"
                    class="text-left rounded-md ${isLeader ? "bg-primary-soft border border-primary" : "bg-surface-container-low hover:bg-surface-container"} p-gutter-md flex flex-col gap-gutter-xs">
                    <div class="flex items-center justify-between w-full">
                      <span class="font-title text-title-md text-on-surface">${esc(opt.label)}</span>
                      <span class="font-mono text-mono-sm ${isLeader ? "text-primary" : "text-on-surface-variant"} tabular-nums">${opt.votes} votes (${opt.share_pct}%)</span>
                    </div>
                    <div class="w-full h-2 rounded-full bg-surface-container-lowest overflow-hidden">
                      <div class="h-full ${isLeader ? "bg-primary" : "bg-secondary"} rounded-full transition-all" style="width: ${Math.max(4, opt.share_pct)}%"></div>
                    </div>
                  </button>
                `;
                })
                .join("")}
            </div>
          `
              : `<p class="font-body text-body-md text-on-surface-variant">No poll created yet in this circle.</p>`
          }
        </div>

        <form id="create-poll-form" class="pt-3 border-t border-outline-variant flex flex-col gap-2">
          <input name="question" required placeholder="New poll question..." />
          <div class="flex gap-2">
            <input name="options" required placeholder="Options (comma-separated)" class="flex-1" />
            <button type="submit" class="px-4 py-1.5 rounded-full bg-secondary text-on-secondary font-label text-label-sm">Create Poll</button>
          </div>
        </form>

        <div class="flex gap-2">
          <button data-nav="group" type="button" class="flex-1 py-3 rounded-full bg-primary text-on-primary text-center font-label text-label-lg hover:bg-primary-container">
            Start Group Order from Winner
          </button>
          ${
            poll && !poll.is_closed
              ? `<button data-close-poll="${esc(poll.poll_id)}" type="button" class="px-4 py-2.5 rounded-full bg-surface-container-low border border-outline-variant font-label text-label-sm">Close</button>`
              : ""
          }
        </div>
      </div>

      <div class="lg:col-span-6 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
        <div class="flex flex-col gap-gutter-md">
          <div class="flex items-center justify-between">
            <h2 class="font-headline text-title-lg text-on-surface">Circle Activity &amp; Chat</h2>
            <div class="flex items-center gap-2">
              <button id="summarize-circle-btn" type="button" class="px-3 py-1 rounded-full bg-primary-soft text-primary font-label text-label-sm">Summarize</button>
              <span class="font-label text-label-sm text-primary">Moderated by Social AI</span>
            </div>
          </div>

          ${
            state.circleSummary
              ? `
            <div class="rounded-md bg-primary-soft border border-primary p-3 text-body-sm">
              <p class="font-label text-label-sm text-on-primary-soft">Social AI Summary</p>
              <p class="text-on-surface mt-1">
                ${state.circleSummary.leading_meal_choice ? `Poll leader: <strong>${esc(state.circleSummary.leading_meal_choice.label)}</strong>. ` : ""}
                Top matching restaurants: ${esc((state.circleSummary.suggested_restaurants || []).map((r) => r.restaurant_name).join(", ") || "GreenBowl Campus Kitchen")}.
              </p>
            </div>
          `
              : ""
          }

          <div id="circle-chat-box" class="flex flex-col gap-gutter-sm max-h-72 overflow-y-auto pr-1">
            ${
              state.messages.length
                ? state.messages
                    .map(
                      (m) => `
                  <div class="rounded-md bg-surface-container-low p-gutter-md flex flex-col gap-gutter-xs">
                    <div class="flex items-center justify-between">
                      <span class="font-label text-label-md text-on-surface">${esc(m.sender_name)}</span>
                      <span class="font-body text-body-sm text-on-surface-variant">${esc(m.moderation_status)}</span>
                    </div>
                    <p class="font-body text-body-md text-on-surface-variant">${esc(m.content)}</p>
                  </div>
                `,
                    )
                    .join("")
                : `<p class="font-body text-body-sm text-on-surface-variant">Join this circle and start chatting in real time!</p>`
            }
          </div>
        </div>

        <form id="chat-form" class="flex items-center gap-gutter-sm pt-gutter-sm border-t border-outline-variant">
          <input id="chat-input" type="text" placeholder="Message ${esc(activeCircle?.name || "Circle")}..." class="flex-1 rounded-full bg-surface-container-low px-gutter-md py-2.5" />
          <button type="submit" class="px-gutter-lg py-2.5 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container">Send</button>
        </form>
      </div>
    </section>
  `;
}

function renderGroupOrder() {
  const go = activeGroupOrder();
  const restaurants = Array.from(
    new Map(state.swiggyMenu.map((m) => [m.restaurant_id, { id: m.restaurant_id, name: m.restaurant_name }])).values(),
  );
  const compatibleMenu = go ? state.swiggyMenu.filter((m) => m.restaurant_id === go.restaurant_id) : state.swiggyMenu;
  const userMap = Object.fromEntries((go?.members || []).map((m) => [m.user_id, m.full_name]));
  const isOrganizer = go && go.organizer_id === state.user.id;
  const myMember = go?.members?.find((m) => m.user_id === state.user.id);

  return `
    <section class="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-md flex flex-wrap items-center justify-between gap-3">
      <div class="flex flex-wrap items-center gap-2">
        <span class="font-label text-label-md text-on-surface-variant">Active Orders:</span>
        ${state.groupOrders
          .slice(0, 5)
          .map(
            (o) => `
          <button data-select-go="${esc(o.group_id)}" type="button" class="px-3 py-1.5 rounded-full font-label text-label-sm border ${go?.group_id === o.group_id ? "bg-primary text-on-primary border-primary" : "bg-surface-container-low text-on-surface border-outline-variant"}">
            ${esc(o.restaurant)} (${esc(o.status)})
          </button>
        `,
          )
          .join("")}
      </div>

      <form id="new-go-form" class="flex flex-wrap items-center gap-2">
        <select name="restaurant_id" class="rounded-full">
          ${restaurants.map((r) => `<option value="${esc(r.id)}">${esc(r.name)}</option>`).join("")}
        </select>
        <button type="submit" class="px-4 py-1.5 rounded-full bg-secondary text-on-secondary font-label text-label-sm">+ New Group Order</button>
      </form>
    </section>

    ${
      !go
        ? `<div class="rounded-lg bg-surface-container-low border border-outline-variant p-8 text-center font-body text-body-lg text-on-surface-variant">Create a group order above or add any meal from the Dashboard!</div>`
        : `
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-gutter-xl items-start">
        <section class="lg:col-span-8 flex flex-col gap-gutter-lg">
          <div class="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-wrap items-center justify-between gap-gutter-md">
            <div>
              <h2 class="font-headline text-title-lg text-on-surface">Participants (${go.members.length} Students)</h2>
              <p class="font-body text-body-sm text-on-surface-variant">All selections verified against vegetarian and allergen constraints</p>
            </div>
            ${
              isOrganizer && go.status === "draft" && state.directory.length
                ? `
              <form id="invite-member-form" class="flex items-center gap-2">
                <select name="user_id" class="rounded-full">
                  ${state.directory.map((d) => `<option value="${esc(d.user_id)}">${esc(d.full_name)}</option>`).join("")}
                </select>
                <button type="submit" class="inline-flex items-center gap-gutter-xs px-gutter-md py-2.5 rounded-full bg-secondary text-on-secondary font-label text-label-md hover:opacity-90">
                  ${icon("person_add", "w-4 h-4")}
                  <span>Invite Friends</span>
                </button>
              </form>
            `
                : ""
            }
          </div>

          ${
            go.status === "draft"
              ? `
            <div class="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-3">
              <div class="flex items-center justify-between">
                <h3 class="font-headline text-title-md text-on-surface">Add Compatible Menu Items (${esc(go.restaurant)})</h3>
                <span class="font-label text-label-sm text-primary">Dietary &amp; Allergy Verified</span>
              </div>
              <form id="add-go-item-form" class="flex flex-wrap gap-2">
                <select name="item_id" class="flex-1">
                  ${compatibleMenu.map((m) => `<option value="${esc(m.item_id)}">${esc(m.name)} — ₹${Math.round(m.price_inr)} (${esc(m.diet_type)})</option>`).join("")}
                </select>
                <input name="quantity" type="number" min="1" max="10" value="1" class="w-20 font-mono" />
                <button type="submit" class="px-5 py-2 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container">Add Item</button>
              </form>
            </div>
          `
              : ""
          }

          <div class="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
            <h3 class="font-headline text-title-lg text-on-surface">Individual Cost Breakdown</h3>
            <div class="overflow-x-auto">
              <table class="w-full text-left">
                <thead>
                  <tr class="border-b border-outline-variant">
                    <th class="py-3 font-label text-label-md text-on-surface-variant">Member</th>
                    <th class="py-3 font-label text-label-md text-on-surface-variant">Items Subtotal</th>
                    <th class="py-3 font-label text-label-md text-on-surface-variant">Fees Share</th>
                    <th class="py-3 font-label text-label-md text-on-surface-variant">Offer Share</th>
                    <th class="py-3 font-label text-label-md text-on-surface-variant">Payable</th>
                  </tr>
                </thead>
                <tbody class="divide-y">
                  ${(go.member_breakdown || [])
                    .map(
                      (mb) => `
                    <tr>
                      <td class="py-3 font-title text-title-md text-on-surface">${esc(mb.full_name)}</td>
                      <td class="py-3 font-mono text-mono-md text-on-surface tabular-nums">₹${mb.items_subtotal_inr.toFixed(0)}</td>
                      <td class="py-3 font-mono text-mono-md text-on-surface-variant tabular-nums">₹${mb.fee_share_inr.toFixed(0)}</td>
                      <td class="py-3 font-mono text-mono-md text-primary tabular-nums">-₹${mb.discount_share_inr.toFixed(0)}</td>
                      <td class="py-3 font-mono text-mono-md text-on-surface tabular-nums">₹${mb.payable_inr.toFixed(0)}</td>
                    </tr>
                  `,
                    )
                    .join("")}
                </tbody>
              </table>
            </div>

            ${
              go.items.length
                ? `
              <div class="pt-3 border-t border-outline-variant flex flex-col gap-2">
                <p class="font-label text-label-sm text-on-surface-variant">Cart Items</p>
                ${go.items
                  .map(
                    (it) => `
                  <div class="flex items-center justify-between rounded-md bg-surface-container-low px-3 py-2">
                    <span class="font-body text-body-sm text-on-surface">
                      <strong>${esc(userMap[it.user_id] || "Member")}</strong>: ${it.quantity}× ${esc(it.item_name)}
                    </span>
                    <div class="flex items-center gap-3">
                      <span class="font-mono text-mono-sm text-on-surface tabular-nums">₹${it.line_total_inr.toFixed(0)}</span>
                      ${
                        go.status === "draft" && (isOrganizer || it.user_id === state.user.id)
                          ? `<button data-remove-go-item="${esc(it.id)}" type="button" class="text-error font-label text-label-sm hover:underline">Remove</button>`
                          : ""
                      }
                    </div>
                  </div>
                `,
                  )
                  .join("")}
              </div>
            `
                : ""
            }
          </div>
        </section>

        <aside class="lg:col-span-4 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
          <div class="flex items-center justify-between">
            <h2 class="font-headline text-title-lg text-on-surface">Group Cart</h2>
            <span class="px-2 py-0.5 rounded bg-primary-soft text-on-primary-soft font-label text-label-sm">${go.status === "confirmed" ? "Confirmed" : "Cart Ready"}</span>
          </div>

          <div class="flex flex-col gap-gutter-sm py-gutter-sm border-y border-outline-variant">
            <div class="flex items-center justify-between">
              <span class="font-body text-body-md text-on-surface-variant">Individual Total (${go.members.length})</span>
              <span class="font-mono text-mono-md text-on-surface tabular-nums">₹${go.subtotal.toFixed(0)}</span>
            </div>
            <div class="flex items-center justify-between">
              <span class="font-body text-body-md text-primary">Group Offer (${esc(go.applied_offer_code || state.selectedOfferCode || "None")})</span>
              <span class="font-mono text-mono-md text-primary tabular-nums">-₹${go.discount.toFixed(0)}</span>
            </div>
            <div class="flex items-center justify-between">
              <span class="font-body text-body-md text-on-surface-variant">Delivery &amp; Platform Fees</span>
              <span class="font-mono text-mono-md text-on-surface tabular-nums">₹${go.fees.toFixed(0)}</span>
            </div>
          </div>

          <div class="flex items-center justify-between">
            <span class="font-headline text-title-lg text-on-surface">Group Total</span>
            <span class="font-mono text-headline-md text-primary tabular-nums">₹${go.final_total.toFixed(0)}</span>
          </div>

          ${
            go.status === "draft"
              ? `
            <div>
              <label class="block font-label text-label-sm text-on-surface-variant mb-1">Offer Code (Server Validated)</label>
              <select id="offer-select" class="w-full font-mono text-mono-sm">
                <option value="" ${state.selectedOfferCode === "" ? "selected" : ""}>No Offer</option>
                <option value="CAMPUSGROUP10" ${state.selectedOfferCode === "CAMPUSGROUP10" ? "selected" : ""}>CAMPUSGROUP10 (10% off ≥ ₹500)</option>
                <option value="NUTRI50" ${state.selectedOfferCode === "NUTRI50" ? "selected" : ""}>NUTRI50 (Flat ₹50 off ≥ ₹250)</option>
              </select>
            </div>
            <label class="flex items-start gap-2 text-body-sm text-on-surface-variant">
              <input id="confirm-checkbox" type="checkbox" checked class="mt-0.5" />
              <span>Explicit confirmation required before Swiggy Food MCP placement.</span>
            </label>
            ${
              myMember
                ? `<button id="toggle-ready-btn" type="button" class="w-full py-2 rounded-full border border-outline-variant bg-surface-container-low font-label text-label-sm">
                    ${myMember.payment_ready ? "✓ My Split Ready" : "Mark My Split Ready"}
                   </button>`
                : ""
            }
            <button id="confirm-go-btn" ${!isOrganizer || !go.items.length ? "disabled" : ""} type="button"
              class="w-full py-3.5 rounded-full bg-primary text-on-primary font-label text-label-lg hover:bg-primary-container">
              Confirm ₹${go.final_total.toFixed(0)} Order 🎉
            </button>
          `
              : `
            <div class="rounded-md bg-primary-soft border border-primary p-3 text-body-sm text-on-primary-soft">
              Order Ref: <span class="font-mono">${esc(go.external_order_ref || go.group_id)}</span>
            </div>
            <button id="replay-cheer-btn" type="button" class="w-full py-3 rounded-full bg-secondary text-on-secondary font-label text-label-md">
              🎉 Celebrate &amp; Track Live Order
            </button>
          `
          }
        </aside>
      </div>
    `
    }
  `;
}

function renderCampusFest() {
  const verified = state.events.filter((e) => e.is_verified);
  const featured = verified[0] || state.events[0];
  const forecast = state.forecast;

  return `
    ${
      featured
        ? `
      <section class="rounded-lg bg-surface-container-lowest border border-outline-variant overflow-hidden grid grid-cols-1 lg:grid-cols-12">
        <div class="lg:col-span-5 bg-surface-container-low">
          <img src="${ASSETS.fest}" alt="" class="w-full h-full min-h-[260px] object-cover" />
        </div>
        <div class="lg:col-span-7 p-gutter-xl flex flex-col justify-between gap-gutter-md">
          <div class="flex flex-col gap-gutter-sm">
            <div class="flex flex-wrap items-center gap-gutter-sm">
              <span class="px-2.5 py-1 rounded ${featured.is_verified ? "bg-primary-soft text-on-primary-soft" : "bg-secondary-soft text-on-secondary-soft"} font-label text-label-sm">
                ${featured.is_verified ? `Verified by ${esc(featured.source_name)}` : `Proposed (${esc(featured.source_name)})`}
              </span>
              <span class="font-body text-body-sm text-on-surface-variant">${esc(featured.location)} • ${esc(featured.campus)}</span>
            </div>
            <h2 class="font-headline text-headline-lg text-on-surface">${esc(featured.title)}</h2>
            <p class="font-body text-body-md text-on-surface-variant">${esc(featured.description)}</p>
          </div>
          <div class="flex flex-wrap items-center gap-gutter-md">
            <button data-nav="group" type="button" class="px-gutter-lg py-3 rounded-full bg-secondary text-on-secondary font-label text-label-lg hover:opacity-90">
              Join Event Group Order
            </button>
            <button data-join-event="${esc(featured.id)}" type="button" class="px-gutter-lg py-3 rounded-full bg-primary text-on-primary font-label text-label-lg hover:bg-primary-container">
              RSVP Event (+25 pts)
            </button>
            <span class="font-mono text-mono-sm text-on-surface-variant tabular-nums">${featured.attendee_count} students attending</span>
          </div>
        </div>
      </section>
    `
        : ""
    }

    <section class="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
      <div class="lg:col-span-8 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
        <div class="flex items-center justify-between">
          <h2 class="font-headline text-title-lg text-on-surface">Verified Food Stalls &amp; Menus</h2>
          <span class="font-label text-label-sm text-primary">Filtered for Diet &amp; Allergies</span>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
          ${(featured?.food_stalls || [])
            .map(
              (st) => `
            <div class="rounded-md bg-surface-container-low p-gutter-md flex flex-col gap-gutter-xs">
              <div class="flex items-center justify-between">
                <span class="font-title text-title-md text-on-surface">${esc(st.name)}</span>
                <span class="font-mono text-mono-sm text-primary tabular-nums">₹${esc(st.price_inr || "120")}</span>
              </div>
              <p class="font-body text-body-sm text-on-surface-variant">${esc(st.specialty)}</p>
              <span class="font-label text-label-sm text-primary">Allergen disclosed</span>
            </div>
          `,
            )
            .join("")}
        </div>

        <form id="create-event-form" class="pt-4 border-t border-outline-variant grid grid-cols-1 sm:grid-cols-2 gap-3">
          <p class="sm:col-span-2 font-label text-label-md text-on-surface">Submit Campus Event Proposal</p>
          <input name="title" required placeholder="Event Title" />
          <input name="location" required placeholder="Location (e.g. SAC Lawn)" />
          <input name="source_name" required placeholder="Club / Organizer Source" />
          <button type="submit" class="rounded-full bg-primary text-on-primary font-label text-label-md py-2">Submit Proposal</button>
        </form>
      </div>

      <div class="lg:col-span-4 rounded-lg bg-surface-container-low border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
        <div class="flex flex-col gap-gutter-sm">
          <h2 class="font-headline text-title-lg text-on-surface">Organizer Demand Forecast</h2>
          <p class="font-body text-body-sm text-on-surface-variant">Category estimates from ML &amp; poll signals:</p>
          <form id="forecast-controls" class="grid grid-cols-2 gap-2 text-body-sm">
            <label class="flex items-center gap-2"><input type="checkbox" name="festival_flag" ${state.forecastParams.festival_flag ? "checked" : ""} /> Festival Surge</label>
            <label class="flex items-center gap-2"><input type="checkbox" name="rain_flag" ${state.forecastParams.rain_flag ? "checked" : ""} /> Rainy Weather</label>
          </form>
          <div class="flex flex-col gap-gutter-xs pt-gutter-xs">
            ${(forecast?.category_predictions || [])
              .map(
                (p) => `
              <div class="flex items-center justify-between">
                <span class="font-body text-body-md text-on-surface">${esc(p.category)}</span>
                <span class="font-mono text-mono-md text-primary tabular-nums">${p.predicted_orders} orders</span>
              </div>
            `,
              )
              .join("")}
          </div>
        </div>
        <span class="font-body text-body-sm text-on-surface-variant">Model: ${esc(forecast?.model_used || "ML")} (${esc(forecast?.lag_source || "history")})</span>
      </div>
    </section>
  `;
}

function renderRewards() {
  const r = state.rewards || { total_points: 0, tier: "Explorer", ledger: [] };
  const ml = state.mlEval;
  const nut = ml?.nutrition_recommender?.nutricircle_hybrid_recommender;
  const cm = ml?.circle_matcher?.circle_match_engine;
  const fc = ml?.demand_forecaster?.model_comparisons;

  return `
    <section class="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg">
      <div class="lg:col-span-6 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-4">
        <div class="flex items-center justify-between">
          <div>
            <h2 class="font-headline text-title-lg text-on-surface">Reward AI Ledger</h2>
            <p class="font-body text-body-sm text-on-surface-variant">${esc(r.policy_notice || "Balanced participation points")}</p>
          </div>
          <span class="px-3 py-1 rounded-full bg-primary-soft text-primary font-mono text-title-md tabular-nums">${r.total_points} pts • ${esc(r.tier)}</span>
        </div>

        <div class="flex flex-col gap-2 max-h-72 overflow-y-auto">
          ${(r.ledger || [])
            .map(
              (entry) => `
            <div class="rounded-md bg-surface-container-low p-3 flex items-center justify-between">
              <div>
                <p class="font-title text-title-md text-on-surface">${esc(entry.reason)}</p>
                <p class="font-mono text-mono-sm text-on-surface-variant">${esc(entry.activity)}</p>
              </div>
              <span class="font-mono text-mono-md text-primary tabular-nums">+${entry.points} pts</span>
            </div>
          `,
            )
            .join("")}
        </div>
      </div>

      <div class="lg:col-span-6 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-4">
        <h2 class="font-headline text-title-lg text-on-surface">Campus Leaderboard</h2>
        <div class="flex flex-col gap-2">
          ${state.leaderboard
            .map(
              (row) => `
            <div class="rounded-md ${row.user_id === state.user.id ? "bg-primary-soft border border-primary" : "bg-surface-container-low"} px-4 py-2.5 flex items-center justify-between">
              <div class="flex items-center gap-3">
                <span class="font-mono text-mono-md text-secondary">#${row.rank}</span>
                <div>
                  <p class="font-title text-title-md text-on-surface">${esc(row.full_name)}</p>
                  <p class="font-body text-body-sm text-on-surface-variant">${esc(row.campus)}</p>
                </div>
              </div>
              <span class="font-mono text-mono-md text-primary tabular-nums">${row.total_points} pts</span>
            </div>
          `,
            )
            .join("")}
        </div>
      </div>
    </section>

    ${
      ml
        ? `
      <section class="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-4">
        <div>
          <h2 class="font-headline text-title-lg text-on-surface">AI Model Performance Summary</h2>
          <p class="font-body text-body-sm text-on-surface-variant">${esc(ml.dataset_notice)}</p>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div class="rounded-md bg-primary-soft p-4">
            <p class="font-label text-label-sm text-on-primary-soft">Nutrition Recommendation</p>
            <p class="font-mono text-headline-md text-primary mt-1">NDCG@5: ${nut?.ndcg_at_5}</p>
            <p class="font-body text-body-sm text-on-primary-soft mt-1">Precision@5: ${nut?.precision_at_5} • Allergen Safety: ${(nut?.allergen_safety_rate * 100).toFixed(0)}%</p>
          </div>
          <div class="rounded-md bg-secondary-soft p-4">
            <p class="font-label text-label-sm text-on-secondary-soft">Circle Match AI</p>
            <p class="font-mono text-headline-md text-secondary mt-1">Recall@3: ${cm?.recall_at_3} • MRR: ${cm?.mrr}</p>
            <p class="font-body text-body-sm text-on-secondary-soft mt-1">KMeans Silhouette: ${cm?.kmeans_silhouette_score} • Privacy Leaks: ${cm?.privacy_leak_count}</p>
          </div>
          <div class="rounded-md bg-surface-container-low p-4">
            <p class="font-label text-label-sm text-on-surface-variant">Demand Forecasting (${esc(ml.demand_forecaster?.selected_best_model)})</p>
            <p class="font-mono text-headline-md text-on-surface mt-1">MAE: ${fc?.[ml.demand_forecaster?.selected_best_model]?.mae} • R²: ${fc?.[ml.demand_forecaster?.selected_best_model]?.r2}</p>
            <p class="font-body text-body-sm text-on-surface-variant mt-1">Moving Avg Baseline MAE: ${fc?.moving_average_baseline?.mae}</p>
          </div>
        </div>
      </section>
    `
        : ""
    }
  `;
}

function renderShell() {
  const user = state.user;
  const firstName = (user.full_name || "Student").split(" ")[0];
  const go = activeGroupOrder();
  const groupBadgeCount = go ? go.members.length : 0;
  const allergyText = (user.allergies || []).length
    ? `No ${user.allergies.map((a) => a.ingredient).join(", ")} Filter Active`
    : "Allergen Check Ready";
  const points = state.rewards?.total_points || 0;

  const navItems = [
    { id: "dashboard", label: "Dashboard", mobileLabel: "Home", icon: "dashboard" },
    { id: "nutrition", label: "Nutrition AI", mobileLabel: "Nutrition", icon: "eco" },
    { id: "circles", label: "Circles", mobileLabel: "Circles", icon: "groups" },
    { id: "group", label: "Group Order", mobileLabel: "Group", icon: "shopping_bag", badge: groupBadgeCount },
    { id: "campusfest", label: "CampusFest", mobileLabel: "Fest", icon: "celebration" },
  ];

  const capitalize = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ") : "");
  const titles = {
    dashboard: [`Good afternoon, ${esc(firstName)}`, `${esc(capitalize(user.primary_goal))} • ₹${Math.round(user.budget_max)} lunch budget • ${esc(capitalize(user.diet_type))}`],
    nutrition: ["Nutrition AI Assistant", "Hybrid scoring: 30% nutrition • 25% preference • 20% budget • 15% taste • 10% rating"],
    circles: ["Circle Match AI & Communities", "Matched on explicitly shared diet, budget, and cuisine preferences—private health data stays hidden"],
    group: [go ? `Group Order • ${esc(go.restaurant)}` : "Group Ordering", `${go ? esc(go.restaurant) : "Campus"} • Group Cart`],
    campusfest: ["CampusFest AI", "Verified campus festivals, food stall discovery, and event group ordering"],
    rewards: ["Reward AI", "Participation points ledger and campus leaderboard"],
  };
  const [headerTitle, headerSub] = titles[state.route] || titles.dashboard;

  let mainContent = "";
  if (state.route === "dashboard") mainContent = renderDashboard();
  else if (state.route === "nutrition") mainContent = renderNutrition();
  else if (state.route === "circles") mainContent = renderCircles();
  else if (state.route === "group") mainContent = renderGroupOrder();
  else if (state.route === "campusfest") mainContent = renderCampusFest();
  else if (state.route === "rewards") mainContent = renderRewards();

  return `
    <div class="min-h-screen flex bg-surface pb-24 lg:pb-0">
      <!-- Persistent Desktop Left Sidebar -->
      <aside class="hidden lg:flex w-64 shrink-0 min-h-screen bg-surface-container-lowest border-r border-outline-variant flex-col justify-between p-gutter-lg sticky top-0 h-screen">
        <div class="flex flex-col gap-gutter-xl">
          <div class="flex items-center gap-gutter-sm">
            <div class="w-10 h-10 rounded-md bg-primary flex items-center justify-center text-on-primary">
              ${icon("nutrition", "w-5 h-5")}
            </div>
            <div>
              <p class="font-headline text-title-md text-on-surface">Swiggy NutriCircle</p>
              <p class="font-body text-body-sm text-on-surface-variant">AI Campus Ecosystem</p>
            </div>
          </div>

          <nav aria-label="Primary navigation" class="flex flex-col gap-gutter-xs">
            ${navItems
              .map((n) => {
                const active = state.route === n.id;
                return `
                <button data-nav="${n.id}" type="button" class="flex items-center justify-between gap-gutter-sm px-gutter-md py-3 rounded-md font-label text-label-lg ${active ? "bg-primary-soft text-on-primary-soft" : "text-on-surface-variant hover:bg-surface-container-low"}">
                  <span class="flex items-center gap-gutter-sm">
                    ${icon(n.icon, `w-5 h-5 ${active ? "text-primary" : ""}`)}
                    <span>${n.label}</span>
                  </span>
                  ${
                    n.badge
                      ? `<span role="status" class="inline-flex items-center justify-center min-w-[20px] h-5 px-1.5 rounded-full bg-secondary text-on-secondary font-label text-label-sm tabular-nums">${n.badge}</span>`
                      : ""
                  }
                </button>
              `;
              })
              .join("")}
          </nav>
        </div>

        <div class="rounded-lg bg-surface-container-low border border-outline-variant p-gutter-md flex flex-col gap-gutter-sm">
          <div class="flex items-center gap-gutter-sm">
            <img src="${ASSETS.avatar}" alt="" class="w-10 h-10 rounded-full object-cover bg-primary-soft" />
            <div class="min-w-0 flex-1">
              <p class="font-title text-title-md text-on-surface truncate">${esc(user.full_name)}</p>
              <p class="font-body text-body-sm text-on-surface-variant truncate">${esc(user.campus)}</p>
            </div>
          </div>
          <button data-nav="rewards" type="button" class="flex items-center justify-between pt-gutter-xs border-t border-outline-variant w-full hover:opacity-80">
            <span class="font-label text-label-sm text-on-surface-variant">Reward AI</span>
            <span class="font-mono text-mono-sm text-primary tabular-nums">${points} pts</span>
          </button>
          <button id="logout-btn" type="button" class="text-left font-label text-label-sm text-on-surface-variant hover:underline">
            Switch Account / Sign Out
          </button>
        </div>
      </aside>

      <!-- Main Workspace -->
      <div class="flex-1 flex flex-col min-w-0">
        <!-- Sticky Mobile Header -->
        <header class="lg:hidden sticky top-0 z-20 bg-surface-container-lowest border-b border-outline-variant px-gutter-md py-3 flex items-center justify-between gap-gutter-sm">
          <div class="flex items-center gap-gutter-sm">
            <div class="w-9 h-9 rounded-md bg-primary flex items-center justify-center text-on-primary">
              ${icon("nutrition", "w-5 h-5")}
            </div>
            <div>
              <p class="font-headline text-title-md text-on-surface">Swiggy NutriCircle</p>
              <p class="font-body text-body-sm text-on-surface-variant">${esc(allergyText)} • ₹${Math.round(user.budget_max)} cap</p>
            </div>
          </div>
          <div class="flex items-center gap-gutter-xs">
            <button data-nav="rewards" type="button" class="px-2 py-1 rounded-full bg-primary-soft text-on-primary-soft font-mono text-mono-sm tabular-nums">${points} pts</button>
            <img src="${ASSETS.avatar}" alt="" class="w-8 h-8 rounded-full object-cover" />
          </div>
        </header>

        <!-- Shared Desktop Header -->
        <header class="hidden lg:flex bg-surface-container-lowest border-b border-outline-variant px-gutter-xl py-gutter-md items-center justify-between gap-gutter-md">
          <div>
            <h1 class="font-headline text-headline-md text-on-surface">${headerTitle}</h1>
            <p class="font-body text-body-sm text-on-surface-variant">${headerSub}</p>
          </div>
          <div class="flex items-center gap-gutter-sm relative">
            <span class="inline-flex items-center gap-gutter-xs px-gutter-md py-1.5 rounded-full bg-error-container text-on-error-container font-label text-label-sm">
              ${icon("shield", "w-4 h-4")}
              <span>${esc(allergyText)}</span>
            </span>
            <span class="inline-flex items-center gap-gutter-xs px-gutter-md py-1.5 rounded-full ${state.mcpMode === "live_mcp" ? "bg-primary-soft text-on-primary-soft" : "bg-secondary-soft text-on-secondary-soft"} font-label text-label-sm">
              ${icon("verified", `w-4 h-4 ${state.mcpMode === "live_mcp" ? "text-primary" : "text-secondary"}`)}
              <span>${state.mcpMode === "live_mcp" ? "Swiggy MCP (LIVE)" : "Swiggy MCP (SANDBOX)"}</span>
            </span>
            <button id="mute-toggle-btn" type="button" title="Toggle celebration sound" class="inline-flex items-center justify-center w-10 h-10 rounded-full bg-surface-container-lowest border border-outline-variant text-on-surface hover:bg-surface-container-low">
              ${icon(state.muted ? "volume_off" : "volume_up", "w-5 h-5")}
            </button>
            <button id="notif-toggle-btn" type="button" aria-label="Notifications" class="relative inline-flex items-center justify-center w-10 h-10 rounded-full bg-surface-container-lowest border border-outline-variant text-on-surface hover:bg-surface-container-low">
              ${icon("notifications", "w-5 h-5")}
              ${state.notifications.length ? `<span class="absolute top-1.5 right-1.5 w-2.5 h-2.5 rounded-full bg-secondary"></span>` : ""}
            </button>
            ${
              state.showNotifications
                ? `
              <div class="absolute right-0 top-12 w-80 rounded-lg bg-surface-container-lowest border border-outline-variant shadow-xl p-4 z-40 flex flex-col gap-2">
                <p class="font-title text-title-md text-on-surface">Live Activity &amp; Cheers</p>
                ${
                  state.notifications.length
                    ? state.notifications
                        .map(
                          (n) => `<div class="rounded bg-surface-container-low p-2 text-body-sm"><strong>${esc(n.title)}</strong><p class="text-on-surface-variant">${esc(n.subtitle)}</p></div>`,
                        )
                        .join("")
                    : `<p class="text-body-sm text-on-surface-variant">No recent notifications yet.</p>`
                }
              </div>
            `
                : ""
            }
          </div>
        </header>

        <main class="p-gutter-md lg:p-gutter-xl max-w-7xl w-full mx-auto flex flex-col gap-gutter-xl">
          ${mainContent}
        </main>
      </div>

      <!-- Fixed 5-Tab Mobile Bottom Navigation -->
      <nav aria-label="Mobile navigation" class="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-surface-container-lowest border-t border-outline-variant px-gutter-sm py-2 grid grid-cols-5">
        ${navItems
          .map((n) => {
            const active = state.route === n.id;
            return `
            <button data-nav="${n.id}" type="button" class="flex flex-col items-center gap-0.5 ${active ? "text-primary" : "text-on-surface-variant"} font-label text-label-sm">
              ${icon(n.icon, "w-5 h-5")}
              <span>${n.mobileLabel}</span>
            </button>
          `;
          })
          .join("")}
      </nav>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// Render & Event Wiring
// ---------------------------------------------------------------------------

function render() {
  const root = document.getElementById("app");
  if (!root) return;
  if (state.loading && !state.user) {
    root.innerHTML = `
      <div class="min-h-screen bg-surface flex flex-col items-center justify-center gap-3 p-6">
        <div class="w-12 h-12 rounded-md bg-primary flex items-center justify-center text-on-primary animate-pulse">
          ${icon("nutrition", "w-6 h-6")}
        </div>
        <p class="font-headline text-title-lg text-on-surface">Loading Swiggy NutriCircle AI...</p>
      </div>
    `;
    return;
  }
  root.innerHTML = state.user ? renderShell() : renderAuthScreen();
  const chatBox = document.getElementById("circle-chat-box");
  if (chatBox) chatBox.scrollTop = chatBox.scrollHeight;
  bindEvents();
}

function bindEvents() {
  document.getElementById("tab-login")?.addEventListener("click", () => {
    state.authMode = "login";
    state.authError = "";
    render();
  });
  document.getElementById("tab-register")?.addEventListener("click", () => {
    state.authMode = "register";
    state.authError = "";
    render();
  });

  document.getElementById("demo-launch-btn")?.addEventListener("click", async () => {
    try {
      state.authError = "";
      const res = await api.bootstrapDemo();
      setStoredToken(res.access_token);
      await refreshAllData();
      triggerMilestoneCheer("Welcome back, Arun!", "Peanut-free ₹150 profile & live circle loaded.");
    } catch (err) {
      state.authError = err.message;
      render();
      showCheerToast({ title: "Sign-in failed", subtitle: err.message, tone: "error", icon: "error" });
    }
  });

  document.getElementById("auth-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      state.authError = "";
      const res =
        state.authMode === "login"
          ? await api.login({ email: fd.get("email"), password: fd.get("password") })
          : await api.register({
              email: fd.get("email"),
              full_name: fd.get("full_name"),
              campus: fd.get("campus"),
              password: fd.get("password"),
            });
      setStoredToken(res.access_token);
      await refreshAllData();
      triggerMilestoneCheer(`Welcome, ${res.full_name}!`, "Your campus nutrition & social workspace is ready.");
    } catch (err) {
      state.authError = err.message;
      render();
      showCheerToast({ title: "Authentication failed", subtitle: err.message, tone: "error", icon: "error" });
    }
  });

  document.querySelectorAll("[data-nav]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      state.route = btn.dataset.nav;
      state.showNotifications = false;
      render();
      if (state.user) {
        try {
          if (state.route === "group") {
            const [gRes, dRes] = await Promise.all([api.listGroupOrders(), api.getDirectory().catch(() => ({ members: [] }))]);
            state.groupOrders = gRes.group_orders || [];
            state.directory = dRes.members || [];
            render();
          } else if (state.route === "circles") {
            state.circlesData = await api.discoverCircles();
            await loadCircleRoom(state.activeCircleId);
            render();
          } else if (state.route === "rewards") {
            const [rw, lb] = await Promise.all([api.getRewards(), api.getLeaderboard()]);
            state.rewards = rw;
            state.leaderboard = lb.leaderboard || [];
            render();
          }
        } catch {
          // keep current view on transient refresh errors
        }
      }
    });
  });

  const doLogout = async () => {
    try {
      await api.logout();
    } catch {
      // ignore
    }
    if (state.ws) state.ws.close();
    setStoredToken("");
    state.user = null;
    state.loading = false;
    state.authError = "";
    render();
  };
  document.getElementById("logout-btn")?.addEventListener("click", doLogout);

  document.getElementById("mute-toggle-btn")?.addEventListener("click", () => {
    state.muted = !state.muted;
    cheerState.muted = state.muted;
    render();
  });
  document.getElementById("notif-toggle-btn")?.addEventListener("click", () => {
    state.showNotifications = !state.showNotifications;
    render();
  });

  document.getElementById("orchestrator-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = document.getElementById("orch-input")?.value?.trim();
    if (!msg) return;
    try {
      state.aiReply = await api.orchestrate(msg);
      showCheerToast({
        title: `${state.aiReply.agent} responded`,
        subtitle: state.aiReply.response,
        tone: "success",
        icon: "auto_awesome",
      });
      render();
    } catch (err) {
      showCheerToast({ title: "Orchestrator error", subtitle: err.message, tone: "error", icon: "error" });
    }
  });

  document.querySelectorAll("[data-add-item]").forEach((btn) => {
    btn.addEventListener("click", () => handleAddDishToGroup(btn.dataset.addItem));
  });

  document.getElementById("toggle-pref-editor")?.addEventListener("click", () => {
    state.showPrefEditor = !state.showPrefEditor;
    render();
  });

  document.getElementById("pref-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const allergiesRaw = String(fd.get("allergies") || "")
      .split(",")
      .map((s) => s.trim().toLowerCase())
      .filter(Boolean)
      .map((ingredient) => ({ ingredient, severity: "severe" }));
    try {
      await api.updatePreferences({
        diet_type: fd.get("diet_type"),
        budget_min: Math.min(80, Number(fd.get("budget_max"))),
        budget_max: Number(fd.get("budget_max")),
        protein_preference: fd.get("protein_preference"),
        primary_goal: fd.get("primary_goal"),
        allergies: allergiesRaw,
        preferred_cuisines: state.user.preferred_cuisines,
        taste_preferences: state.user.taste_preferences,
        declared_goals: [fd.get("primary_goal")],
      });
      state.showPrefEditor = false;
      await refreshAllData();
      triggerMilestoneCheer("Preferences Updated!", "Meals re-scored with updated safety filters.");
    } catch (err) {
      showCheerToast({ title: "Update failed", subtitle: err.message, tone: "error", icon: "error" });
    }
  });

  document.querySelectorAll("[data-toggle-compare]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.toggleCompare;
      if (state.compareIds.includes(id)) {
        if (state.compareIds.length > 2) state.compareIds = state.compareIds.filter((x) => x !== id);
      } else {
        state.compareIds = [...state.compareIds.slice(-2), id];
      }
      if (state.compareIds.length >= 2) {
        state.comparison = await api.compareDishes(state.compareIds);
        render();
      }
    });
  });

  document.querySelectorAll("[data-join-circle]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const cid = btn.dataset.joinCircle;
      try {
        await api.joinCircle(cid);
        state.circlesData = await api.discoverCircles();
        await loadCircleRoom(cid);
        triggerMilestoneCheer("Joined Circle!", "Real-time chat and meal polls unlocked.");
        render();
      } catch (err) {
        showCheerToast({ title: "Could not join circle", subtitle: err.message, tone: "error", icon: "error" });
      }
    });
  });

  document.querySelectorAll("[data-open-circle]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await loadCircleRoom(btn.dataset.openCircle);
      render();
    });
  });

  document.querySelectorAll("[data-vote-poll]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await api.votePoll(btn.dataset.votePoll, btn.dataset.voteOpt);
        const idx = state.polls.findIndex((p) => p.poll_id === res.poll_id);
        if (idx >= 0) state.polls[idx] = res;
        state.rewards = await api.getRewards();
        triggerMilestoneCheer("Vote Recorded!", "+10 Reward AI pts added to your ledger!");
        render();
      } catch (err) {
        showCheerToast({ title: "Vote rejected", subtitle: err.message, tone: "error", icon: "warning" });
      }
    });
  });

  document.querySelectorAll("[data-close-poll]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await api.closePoll(btn.dataset.closePoll);
        const idx = state.polls.findIndex((p) => p.poll_id === res.poll_id);
        if (idx >= 0) state.polls[idx] = res;
        showCheerToast({ title: "Poll Closed", subtitle: `Winner: ${res.leading_choice?.label || "N/A"}`, tone: "success", icon: "verified" });
        render();
      } catch (err) {
        showCheerToast({ title: "Could not close poll", subtitle: err.message, tone: "error", icon: "error" });
      }
    });
  });

  document.getElementById("create-poll-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const opts = String(fd.get("options") || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    try {
      const created = await api.createPoll(state.activeCircleId, { question: fd.get("question"), options: opts });
      state.polls.unshift(created);
      showCheerToast({ title: "Poll Published!", subtitle: created.question, tone: "success", icon: "groups" });
      render();
    } catch (err) {
      showCheerToast({ title: "Poll failed", subtitle: err.message, tone: "error", icon: "error" });
    }
  });

  document.getElementById("summarize-circle-btn")?.addEventListener("click", async () => {
    try {
      state.circleSummary = await api.getCircleSummary(state.activeCircleId);
      render();
    } catch (err) {
      showCheerToast({ title: "Summary unavailable", subtitle: err.message, tone: "error", icon: "error" });
    }
  });

  document.getElementById("chat-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = document.getElementById("chat-input");
    const content = input?.value?.trim();
    if (!content) return;
    try {
      const msg = await api.postMessage(state.activeCircleId, content);
      if (!state.messages.some((m) => m.id === msg.id)) {
        state.messages.push(msg);
      }
      input.value = "";
      render();
    } catch (err) {
      showCheerToast({ title: "Message blocked", subtitle: err.message, tone: "error", icon: "warning" });
    }
  });

  document.querySelectorAll("[data-select-go]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeGroupOrderId = btn.dataset.selectGo;
      render();
    });
  });

  document.getElementById("new-go-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      const created = await api.createGroupOrder({
        restaurant_id: fd.get("restaurant_id"),
        delivery_address: `North Hostel Gate, ${state.user.campus}`,
        circle_id: state.activeCircleId,
      });
      state.groupOrders.unshift(created);
      state.activeGroupOrderId = created.group_id;
      showCheerToast({ title: "Group Order Created!", subtitle: created.restaurant, tone: "success", icon: "shopping_bag" });
      render();
    } catch (err) {
      showCheerToast({ title: "Create failed", subtitle: err.message, tone: "error", icon: "error" });
    }
  });

  document.getElementById("invite-member-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const go = activeGroupOrder();
    const fd = new FormData(e.target);
    try {
      const updated = await api.inviteToGroupOrder(go.group_id, fd.get("user_id"));
      state.groupOrders = state.groupOrders.map((o) => (o.group_id === updated.group_id ? updated : o));
      showCheerToast({ title: "Friend Invited!", subtitle: "They can now add compatible meals.", tone: "success", icon: "person_add" });
      render();
    } catch (err) {
      showCheerToast({ title: "Invite failed", subtitle: err.message, tone: "error", icon: "error" });
    }
  });

  document.getElementById("add-go-item-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const go = activeGroupOrder();
    const fd = new FormData(e.target);
    try {
      const updated = await api.addGroupOrderItem(go.group_id, fd.get("item_id"), Number(fd.get("quantity") || 1));
      state.groupOrders = state.groupOrders.map((o) => (o.group_id === updated.group_id ? updated : o));
      triggerMilestoneCheer("Item Added!", `Group total now ₹${updated.final_total.toFixed(0)}`);
      render();
    } catch (err) {
      showCheerToast({ title: "Item rejected", subtitle: err.message, tone: "error", icon: "warning" });
    }
  });

  document.querySelectorAll("[data-remove-go-item]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const go = activeGroupOrder();
      try {
        const updated = await api.removeGroupOrderItem(go.group_id, btn.dataset.removeGoItem);
        state.groupOrders = state.groupOrders.map((o) => (o.group_id === updated.group_id ? updated : o));
        render();
      } catch (err) {
        showCheerToast({ title: "Remove failed", subtitle: err.message, tone: "error", icon: "error" });
      }
    });
  });

  document.getElementById("offer-select")?.addEventListener("change", (e) => {
    state.selectedOfferCode = e.target.value;
    render();
  });

  document.getElementById("toggle-ready-btn")?.addEventListener("click", async () => {
    const go = activeGroupOrder();
    const myMember = go?.members?.find((m) => m.user_id === state.user.id);
    try {
      const updated = await api.togglePaymentReady(go.group_id, !myMember?.payment_ready);
      state.groupOrders = state.groupOrders.map((o) => (o.group_id === updated.group_id ? updated : o));
      render();
    } catch (err) {
      showCheerToast({ title: "Update failed", subtitle: err.message, tone: "error", icon: "error" });
    }
  });

  const showCelebrationForOrder = async (orderSummary) => {
    let tracking = null;
    try {
      tracking = await api.trackOrder(orderSummary.group_id);
    } catch {
      // fallback
    }
    triggerOrderCelebration({
      orderSummary,
      trackingData: tracking,
      onClose: () => render(),
      onShareCheer: async () => {
        try {
          await api.postMessage(
            state.activeCircleId,
            `🎉 Group order confirmed at ${orderSummary.restaurant}! Total ₹${orderSummary.final_total.toFixed(0)} (saved ₹${orderSummary.discount.toFixed(0)} together)!`,
          );
          state.route = "circles";
          await loadCircleRoom(state.activeCircleId);
        } catch {
          // ignore
        }
        render();
      },
    });
  };

  document.getElementById("confirm-go-btn")?.addEventListener("click", async () => {
    const go = activeGroupOrder();
    const checked = document.getElementById("confirm-checkbox")?.checked;
    try {
      const confirmed = await api.confirmGroupOrder(go.group_id, {
        explicit_confirmation: Boolean(checked),
        offer_code: state.selectedOfferCode || null,
        idempotency_key: `web-${go.group_id}-${Date.now()}`,
      });
      state.groupOrders = state.groupOrders.map((o) => (o.group_id === confirmed.group_id ? confirmed : o));
      state.rewards = await api.getRewards();
      addNotification(`Order confirmed at ${confirmed.restaurant}!`, `Saved ₹${confirmed.discount.toFixed(0)} • +35 Reward AI pts`);
      await showCelebrationForOrder(confirmed);
    } catch (err) {
      showCheerToast({ title: "Order could not be confirmed", subtitle: err.message, tone: "error", icon: "error" });
    }
  });

  document.getElementById("replay-cheer-btn")?.addEventListener("click", async () => {
    const go = activeGroupOrder();
    if (go) await showCelebrationForOrder(go);
  });

  document.querySelectorAll("[data-join-event]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const updated = await api.joinEvent(btn.dataset.joinEvent);
        state.events = state.events.map((ev) => (ev.id === updated.id ? updated : ev));
        state.rewards = await api.getRewards();
        triggerMilestoneCheer(`Joined ${updated.title}!`, updated.is_verified ? "+25 Reward AI pts awarded!" : "Event RSVP saved!");
        render();
      } catch (err) {
        showCheerToast({ title: "Could not join event", subtitle: err.message, tone: "error", icon: "error" });
      }
    });
  });

  document.getElementById("create-event-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const start = new Date(Date.now() + 86400000);
    const end = new Date(start.getTime() + 4 * 3600000);
    try {
      const created = await api.createEvent({
        title: fd.get("title"),
        location: fd.get("location"),
        campus: state.user.campus,
        start_time: start.toISOString(),
        end_time: end.toISOString(),
        source_name: fd.get("source_name"),
      });
      state.events.push(created);
      showCheerToast({
        title: "Event Submitted",
        subtitle: `Status: ${created.verification_status} (requires organizer verification)`,
        tone: "orange",
        icon: "celebration",
      });
      render();
    } catch (err) {
      showCheerToast({ title: "Submit failed", subtitle: err.message, tone: "error", icon: "error" });
    }
  });

  document.getElementById("forecast-controls")?.addEventListener("change", async (e) => {
    const form = e.currentTarget;
    state.forecastParams.festival_flag = form.festival_flag.checked;
    state.forecastParams.rain_flag = form.rain_flag.checked;
    try {
      state.forecast = await api.forecastDemand(state.forecastParams);
      render();
    } catch {
      // ignore
    }
  });
}

// Auto-bootstrap into the Stitch Dashboard on initial visit when development mode allows
(async function init() {
  render();
  if (getStoredToken()) {
    await refreshAllData();
    if (state.user) return;
  }
  try {
    const res = await api.bootstrapDemo();
    setStoredToken(res.access_token);
    await refreshAllData();
  } catch {
    state.loading = false;
    render();
  }
})();
