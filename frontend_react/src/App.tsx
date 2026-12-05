import { useCallback, useEffect, useMemo, useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { api, getStoredToken, setStoredToken } from "./api/client";
import { AuthGate } from "./components/AuthGate";
import { ShellLayout, type ShellNotificationItem } from "./components/ShellLayout";
import { CampusFestView } from "./views/CampusFestView";
import { CirclesView } from "./views/CirclesView";
import { DashboardView } from "./views/DashboardView";
import { GroupOrderView } from "./views/GroupOrderView";
import { NutritionView } from "./views/NutritionView";
import { RewardsView } from "./views/RewardsView";
import type {
  CampusEvent,
  CircleMatch,
  DemoPersona,
  DishRec,
  ExcludedDish,
  GroupOrder,
  HealthInfo,
  TabKey,
  UserMe,
} from "./types";
import { launchConfettiBurst, playSuccessChime } from "./utils/celebrations";

export function App() {
  const [loading, setLoading] = useState(true);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [personas, setPersonas] = useState<DemoPersona[]>([]);
  const [user, setUser] = useState<UserMe | null>(null);
  const [activeTab, setActiveTab] = useState<TabKey>("dashboard");
  const [aiSource, setAiSource] = useState("fallback");
  const [toast, setToast] = useState<{ text: string; tone: "ok" | "err" | "warn" } | null>(null);

  const [recs, setRecs] = useState<DishRec[]>([]);
  const [excluded, setExcluded] = useState<ExcludedDish[]>([]);
  const [circles, setCircles] = useState<CircleMatch[]>([]);
  const [activeCircleId, setActiveCircleId] = useState("");
  const [groupOrders, setGroupOrders] = useState<GroupOrder[]>([]);
  const [activeOrderId, setActiveOrderId] = useState("");
  const [directory, setDirectory] = useState<Array<{ user_id: string; id?: string; full_name: string; campus: string }>>([]);
  const [events, setEvents] = useState<CampusEvent[]>([]);

  const [points, setPoints] = useState(0);
  const [streakDays, setStreakDays] = useState(1);
  const [badges, setBadges] = useState<string[]>([]);
  const [ledger, setLedger] = useState<Array<{ ledger_reference?: string; id?: string; activity: string; points: number; reason?: string; description?: string; created_at: string }>>([]);
  const [leaderboard, setLeaderboard] = useState<Array<{ user_id: string; full_name: string; campus: string; total_points?: number; points?: number }>>([]);
  const [campusLeaderboard, setCampusLeaderboard] = useState<Array<{ campus: string; total_points: number; student_count: number }>>([]);
  const [mlEval, setMlEval] = useState<Record<string, unknown> | null>(null);

  const [celebratingOrder, setCelebratingOrder] = useState<GroupOrder | null>(null);

  const notify = useCallback((text: string, tone: "ok" | "err" | "warn" = "ok") => {
    setToast({ text, tone });
    window.setTimeout(() => setToast((curr) => (curr?.text === text ? null : curr)), 4500);
  }, []);

  const refreshWorkspace = useCallback(async () => {
    const me = await api.getMe();
    const [recRes, cirRes, goRes, dirRes, evRes, rewRes, lbRes, clbRes, evalRes] = await Promise.all([
      api.recommendFood({ top_k: 9 }),
      api.getCircles(),
      api.listGroupOrders(),
      api.getDirectory(),
      api.listEvents(),
      api.getRewards(),
      api.getLeaderboard(),
      api.getCampusLeaderboard(),
      api.getMlEvaluation().catch(() => null),
    ]);
    setUser(me);
    setRecs(recRes.recommendations || []);
    setExcluded(recRes.excluded_items || []);
    if (recRes.ai_source) setAiSource(recRes.ai_source);

    const recCircles = cirRes.recommended_circles || [];
    setCircles(recCircles);
    const joinedCircle = recCircles.find((c) => (c as CircleMatch & { is_joined?: boolean }).is_joined);
    if (activeCircleId && !recCircles.some((c) => c.circle_id === activeCircleId && (c as CircleMatch & { is_joined?: boolean }).is_joined)) {
      setActiveCircleId(joinedCircle ? joinedCircle.circle_id : "");
    } else if (!activeCircleId && joinedCircle) {
      setActiveCircleId(joinedCircle.circle_id);
    }

    const orders = goRes.group_orders || [];
    setGroupOrders(orders);
    if (orders.length > 0 && (!activeOrderId || !orders.some((o) => (o.group_id || o.order_id) === activeOrderId))) {
      setActiveOrderId(orders[0].group_id || orders[0].order_id || "");
    }

    setDirectory(dirRes.members || []);
    setEvents(evRes.events || []);
    setPoints(rewRes.total_points ?? rewRes.points ?? 0);
    setStreakDays(rewRes.healthy_streak_days || me.healthy_streak_days || 1);
    setBadges(rewRes.badges?.length ? rewRes.badges : rewRes.tier ? [rewRes.tier] : []);
    setLedger(rewRes.ledger || []);
    setLeaderboard(lbRes.leaderboard || []);
    setCampusLeaderboard(clbRes.campus_leaderboard || []);
    setMlEval(evalRes);
  }, [activeCircleId, activeOrderId]);

  const refreshTabState = useCallback(
    async (tab: TabKey) => {
      try {
        if (tab === "group") {
          const [goRes, dirRes] = await Promise.all([api.listGroupOrders(), api.getDirectory()]);
          const orders = goRes.group_orders || [];
          setGroupOrders(orders);
          setDirectory(dirRes.members || []);
          if (orders.length > 0 && (!activeOrderId || !orders.some((o) => (o.group_id || o.order_id) === activeOrderId))) {
            setActiveOrderId(orders[0].group_id || orders[0].order_id || "");
          }
        } else if (tab === "rewards") {
          const [rewRes, lbRes, clbRes] = await Promise.all([
            api.getRewards(),
            api.getLeaderboard(),
            api.getCampusLeaderboard(),
          ]);
          setPoints(rewRes.total_points ?? rewRes.points ?? 0);
          setStreakDays(rewRes.healthy_streak_days || 1);
          setBadges(rewRes.badges?.length ? rewRes.badges : rewRes.tier ? [rewRes.tier] : []);
          setLedger(rewRes.ledger || []);
          setLeaderboard(lbRes.leaderboard || []);
          setCampusLeaderboard(clbRes.campus_leaderboard || []);
        } else if (tab === "circles") {
          const cirRes = await api.getCircles();
          setCircles(cirRes.recommended_circles || []);
        }
      } catch {
        // Non-fatal background tab refresh
      }
    },
    [activeOrderId]
  );

  useEffect(() => {
    [
      "/assets/avatar-arun.svg",
      "/assets/campusfest-banner.jpg",
      "/assets/dish-paneer-bowl.jpg",
      "/assets/dish-biryani-thali.svg",
      "/assets/dish-tofu-bowl.svg",
      "/assets/dish-wrap-dosa.svg",
      "/assets/dish-protein-shake.svg",
    ].forEach((src) => {
      const im = new Image();
      im.src = src;
    });
    (async () => {
      try {
        const [h, p] = await Promise.all([
          api.getHealth().catch(() => null) as Promise<HealthInfo | null>,
          api.listDemoPersonas().catch(() => ({ personas: [] })),
        ]);
        setHealth(h);
        setPersonas(p.personas || []);

        if (getStoredToken()) {
          try {
            await refreshWorkspace();
            return;
          } catch {
            setStoredToken(null);
          }
        }
        if (h?.environment !== "production") {
          try {
            const boot = await api.bootstrapDemo();
            setStoredToken(boot.access_token);
            await refreshWorkspace();
          } catch {
            setStoredToken(null);
          }
        }
      } finally {
        setLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleAuthenticated = async (token: string, welcomeNotice?: string) => {
    setStoredToken(token);
    setActiveTab("dashboard");
    await refreshWorkspace();
    if (welcomeNotice) notify(welcomeNotice);
  };

  const handleLogout = () => {
    const token = getStoredToken();
    setStoredToken(null);
    setUser(null);
    if (token) {
      void fetch("/auth/logout", {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      }).catch(() => null);
    }
  };

  const handleSwitchPersona = async (email: string) => {
    try {
      const sw = await api.switchDemoPersona(email);
      await handleAuthenticated(sw.access_token, `Switched demo account to ${sw.full_name} (${sw.campus}).`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Could not switch persona", "err");
    }
  };

  const handleAddToOrderFromDish = async (dish: DishRec) => {
    try {
      let target = groupOrders.find((o) => o.status === "draft" && o.restaurant_id === dish.restaurant_id);
      if (!target) {
        target = await api.createGroupOrder({
          restaurant_id: dish.restaurant_id,
          delivery_address: `${user?.hostel_or_pg || "North Hostel Gate"}, ${user?.campus || "Campus"}`,
        });
      }
      const targetId = target.group_id || target.order_id || "";
      await api.addGroupItem(targetId, dish.item_id, 1);
      await refreshTabState("group");
      setActiveOrderId(targetId);
      setActiveTab("group");
      notify(`Added ${dish.name} to ${target.restaurant || target.restaurant_name} group order!`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed adding dish to group order", "err");
    }
  };

  const handleConfirmedCelebration = (order: GroupOrder) => {
    setCelebratingOrder(order);
    launchConfettiBurst();
    playSuccessChime();
    Promise.all([refreshTabState("group"), refreshTabState("rewards")]).catch(() => null);
  };

  const activeGroupObj = useMemo(
    () => groupOrders.find((o) => (o.group_id || o.order_id) === activeOrderId) || groupOrders[0] || null,
    [groupOrders, activeOrderId]
  );

  const notifications = useMemo<ShellNotificationItem[]>(() => {
    const items: ShellNotificationItem[] = [];
    if (activeGroupObj && activeGroupObj.status === "draft") {
      items.push({
        id: "notif-group",
        title: `Active Group Cart: ${activeGroupObj.restaurant || activeGroupObj.restaurant_name}`,
        detail: `${activeGroupObj.items.length} item(s) • Est. ₹${activeGroupObj.final_total}. Ready checks pending confirmation.`,
        targetTab: "group",
        tone: "secondary",
      });
    }
    const verifiedEv = events.find((e) => e.verification_status === "verified");
    if (verifiedEv) {
      items.push({
        id: "notif-fest",
        title: `Verified CampusFest: ${verifiedEv.title}`,
        detail: `${verifiedEv.food_stalls?.length || 0} food stalls mapped at ${verifiedEv.location}.`,
        targetTab: "campusfest",
        tone: "primary",
      });
    }
    if (circles.length > 0) {
      items.push({
        id: "notif-circle",
        title: `Circle Match: ${circles[0].name} (${Math.round(circles[0].match_score * 100)}%)`,
        detail: "Live lunch polls & chat ready. Allergies remain private.",
        targetTab: "circles",
        tone: "primary",
      });
    }
    if (excluded.length > 0) {
      items.push({
        id: "notif-safety",
        title: `Deterministic Safety Active (${excluded.length} blocked)`,
        detail: "All unsafe & unverified dishes filtered out before AI scoring.",
        targetTab: "nutrition",
        tone: "neutral",
      });
    }
    return items;
  }, [activeGroupObj, events, circles, excluded.length]);

  if (loading) {
    return (
      <div className="min-h-screen bg-surface flex items-center justify-center font-headline text-title-md text-primary">
        Loading Swiggy NutriCircle AI...
      </div>
    );
  }

  if (!user) {
    return <AuthGate personas={personas} onAuthenticated={handleAuthenticated} />;
  }

  const groupBadgeCount = groupOrders.filter((o) => o.status === "draft").reduce((acc, o) => acc + o.items.length, 0);

  return (
    <>
      <ShellLayout
        activeTab={activeTab}
        onSelectTab={(tab) => {
          setActiveTab(tab);
          if (tab === "group" || tab === "rewards" || tab === "circles") {
            refreshTabState(tab);
          }
        }}
        user={user}
        points={points}
        groupOrderBadgeCount={groupBadgeCount}
        activeGroupSummary={
          activeGroupObj
            ? {
                code: activeGroupObj.invite_code || (activeGroupObj.group_id || "").slice(0, 8),
                restaurant: activeGroupObj.restaurant || activeGroupObj.restaurant_name || "Group Cart",
                address: activeGroupObj.delivery_address || user.campus,
              }
            : null
        }
        health={health}
        aiSource={aiSource}
        personas={personas}
        notifications={notifications}
        onSwitchPersona={handleSwitchPersona}
        onLogout={handleLogout}
        toastMessage={toast}
      >
        {activeTab === "dashboard" && (
          <DashboardView
            user={user}
            recs={recs}
            circles={circles}
            groupOrders={groupOrders}
            events={events}
            points={points}
            onNavigate={setActiveTab}
            onUpdateRecs={(newRecs, newEx, src) => {
              setRecs(newRecs);
              setExcluded(newEx);
              if (src) setAiSource(src);
            }}
            onAddToOrder={handleAddToOrderFromDish}
            onAiUsed={setAiSource}
          />
        )}

        {activeTab === "nutrition" && (
          <NutritionView
            user={user}
            recs={recs}
            excluded={excluded}
            onRefreshAll={refreshWorkspace}
            onUpdateRecs={(newRecs, newEx, src) => {
              setRecs(newRecs);
              setExcluded(newEx);
              if (src) setAiSource(src);
            }}
            onAddToOrder={handleAddToOrderFromDish}
            notify={notify}
          />
        )}

        {activeTab === "circles" && (
          <CirclesView
            circles={circles}
            activeCircleId={activeCircleId}
            onSelectCircle={setActiveCircleId}
            onNavigateToGroup={() => setActiveTab("group")}
            onAiUsed={setAiSource}
            notify={notify}
          />
        )}

        {activeTab === "group" && (
          <GroupOrderView
            user={user}
            groupOrders={groupOrders}
            activeOrderId={activeOrderId}
            onSelectOrder={setActiveOrderId}
            directory={directory}
            catalogRecs={recs}
            onRefreshOrder={async () => {
              await refreshTabState("group");
            }}
            onConfirmedCelebration={handleConfirmedCelebration}
            notify={notify}
          />
        )}

        {activeTab === "campusfest" && (
          <CampusFestView
            user={user}
            events={events}
            onRefreshEvents={refreshWorkspace}
            onNavigateToGroup={() => setActiveTab("group")}
            onAiUsed={setAiSource}
            notify={notify}
          />
        )}

        {activeTab === "rewards" && (
          <RewardsView
            points={points}
            streakDays={streakDays}
            badges={badges}
            ledger={ledger}
            leaderboard={leaderboard}
            campusLeaderboard={campusLeaderboard}
            mlEval={mlEval}
          />
        )}
      </ShellLayout>

      {celebratingOrder && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="cheer-dialog-title"
          className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center p-gutter-md"
        >
          <div className="bg-surface-container-lowest border border-outline-variant rounded-lg p-gutter-lg max-w-md w-full text-center flex flex-col gap-gutter-md">
            <div className="w-14 h-14 rounded-full bg-primary-soft text-primary flex items-center justify-center mx-auto">
              <CheckCircle2 className="w-8 h-8" />
            </div>
            <div>
              <h2 id="cheer-dialog-title" className="font-headline text-headline-md text-on-surface">
                Order Confirmed!
              </h2>
              <p className="font-body text-body-md text-on-surface-variant mt-1">
                {celebratingOrder.restaurant || celebratingOrder.restaurant_name} group order placed cleanly via Swiggy
                Food MCP ({celebratingOrder.is_live_swiggy_order ? "LIVE" : "SANDBOX"}).
              </p>
            </div>
            <div className="p-gutter-md rounded-md bg-primary-soft font-label text-label-md text-on-primary-soft tabular-nums">
              Total ₹{celebratingOrder.final_total.toFixed(2)} • Savings ₹{celebratingOrder.discount.toFixed(2)} • +150
              Reward AI pts
            </div>
            <button
              id="cheer-close-btn"
              type="button"
              onClick={() => setCelebratingOrder(null)}
              className="w-full py-3 rounded-full bg-primary text-on-primary font-label text-label-lg hover:bg-primary-container transition-colors duration-state-change"
            >
              Awesome — View Receipt
            </button>
          </div>
        </div>
      )}
    </>
  );
}

export default App;
