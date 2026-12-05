import React, { useEffect, useState } from "react";
import { ArrowRight, Flame, Plus, Send, Sparkles, Wallet } from "lucide-react";
import { api } from "../api/client";
import type { CampusEvent, CircleMatch, DishRec, ExcludedDish, GroupOrder, TabKey, UserMe } from "../types";
import { dishImageSrc } from "../utils/media";

interface DashboardViewProps {
  user: UserMe;
  recs: DishRec[];
  circles: CircleMatch[];
  groupOrders: GroupOrder[];
  events: CampusEvent[];
  points: number;
  onNavigate: (tab: TabKey) => void;
  onUpdateRecs?: (recs: DishRec[], excluded: ExcludedDish[], aiSource?: string) => void;
  onAddToOrder: (dish: DishRec) => void;
  onAiUsed: (source: string) => void;
}

const STUDENT_MODES: Array<{ key: string; label: string }> = [
  { key: "standard", label: "Regular Classes" },
  { key: "exam_week", label: "Exam Week Cram" },
  { key: "gym_day", label: "Post-Gym" },
  { key: "late_night", label: "2AM Night Owl" },
  { key: "mess_closed", label: "Mess Closed Rescue" },
];

const QUICK_AI_PROMPTS = [
  "Veg protein <= ₹100",
  "2AM exam cram fuel",
  "Mess closed group lunch",
];

export const DashboardView: React.FC<DashboardViewProps> = ({
  user,
  recs,
  circles,
  groupOrders,
  events,
  onNavigate,
  onUpdateRecs,
  onAddToOrder,
  onAiUsed,
}) => {
  const [aiQuery, setAiQuery] = useState("");
  const [aiReply, setAiReply] = useState<string>("");
  const [aiBusy, setAiBusy] = useState(false);
  const [activeMode, setActiveMode] = useState(user.routine_mode || "standard");
  const [valueHunter, setValueHunter] = useState(false);
  const [modeBusy, setModeBusy] = useState(false);

  const firstOrder = groupOrders.find((o) => o.status === "draft") || groupOrders[0] || null;
  const topEvent = events.find((e) => e.verification_status === "verified") || events[0] || null;
  const topDish = recs[0] || null;

  useEffect(() => {
    setActiveMode(user.routine_mode || "standard");
  }, [user.routine_mode]);

  useEffect(() => {
    if (!aiQuery) {
      setAiReply(
        topDish
          ? `“${topDish.name} from ${topDish.restaurant_name} scores ${Math.round(topDish.score * 100)}% for your ₹${user.budget_max} budget${
              firstOrder ? ` and pairs with ${firstOrder.members?.length || 1} group cart member(s)` : ""
            }.”`
          : "Ask NutriCircle AI for safe high-protein campus recommendations, circle matches, or fest meals."
      );
    }
  }, [topDish, user.budget_max, firstOrder, aiQuery]);

  const submitOrchestrate = async (queryText: string) => {
    if (!queryText.trim()) return;
    setAiBusy(true);
    try {
      const res = await api.orchestrate(queryText);
      setAiReply(res.response || res.response_text || "Done.");
      if (res.ai_source) onAiUsed(res.ai_source);
      setAiQuery("");
    } catch (err) {
      setAiReply(err instanceof Error ? err.message : "Could not reach orchestrator");
    } finally {
      setAiBusy(false);
    }
  };

  const handleAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    await submitOrchestrate(aiQuery);
  };

  const handleSwitchMode = async (newMode: string, newValue: boolean) => {
    setActiveMode(newMode);
    setValueHunter(newValue);
    if (!onUpdateRecs) return;
    setModeBusy(true);
    try {
      const res = await api.recommendFood({
        routine_mode: newMode,
        budget_mode: newValue,
        rank_by: newValue ? "protein_per_rupee" : "score",
        top_k: 9,
      });
      onUpdateRecs(res.recommendations, res.excluded_items, res.ai_source);
    } catch {
      // Keep current recommendations on transient error
    } finally {
      setModeBusy(false);
    }
  };

  const proteinLogged = topDish?.protein_g ? Number(topDish.protein_g) + 35.5 : 42.0;
  const proteinTarget = 80;
  const proteinLeft = Math.max(0, Math.round(proteinTarget - proteinLogged));
  const pctProtein = Math.min(100, Math.round((proteinLogged / proteinTarget) * 100));
  const energyConsumed = topDish?.calories ? Number(topDish.calories) + 750 : 1210;
  const lunchPrice = topDish?.price_inr ?? user.budget_max;
  const memberCount = firstOrder ? firstOrder.members?.length || firstOrder.member_breakdown?.length || 1 : 0;

  return (
    <div className="flex flex-col gap-gutter-xl">
      {/* Hostel & Campus Survival Mode Strip */}
      <section className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-md flex flex-wrap items-center justify-between gap-gutter-sm">
        <div className="flex flex-wrap items-center gap-gutter-xs">
          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-secondary-soft text-on-secondary-soft font-label text-label-sm">
            <Flame className="w-3.5 h-3.5 text-secondary" />
            <span>{user.hostel_or_pg || "Hostel Gate"} • {user.healthy_streak_days || 1}d Streak</span>
          </span>
          {STUDENT_MODES.map((m) => (
            <button
              key={m.key}
              type="button"
              disabled={modeBusy}
              onClick={() => handleSwitchMode(m.key, valueHunter)}
              className={`px-3 py-1 rounded-full font-label text-label-sm transition-colors duration-state-change ${
                activeMode === m.key
                  ? "bg-primary text-on-primary"
                  : "bg-surface-container-low text-on-surface-variant hover:bg-surface-container border border-outline-variant"
              }`}
            >
              {m.label}
            </button>
          ))}
        </div>

        <button
          type="button"
          disabled={modeBusy}
          onClick={() => handleSwitchMode(activeMode, !valueHunter)}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full font-label text-label-sm transition-colors duration-state-change ${
            valueHunter
              ? "bg-secondary text-on-secondary"
              : "bg-primary-soft text-on-primary-soft border border-primary/40 hover:opacity-90"
          }`}
        >
          <Wallet className="w-3.5 h-3.5" />
          <span>Pocket Value (Prot/₹100): {valueHunter ? "ON" : "OFF"}</span>
        </button>
      </section>

      {/* Row 1: Nutrition Summary (8 cols) + NutriCircle AI (4 cols) */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
        <div className="lg:col-span-8 h-full rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-lg">
          <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
            <div>
              <h2 className="font-headline text-headline-md text-on-surface">Today&apos;s Nutrition Summary</h2>
              <p className="font-body text-body-sm text-on-surface-variant">
                {user.protein_preference} protein {user.diet_type} goal • Verified &amp; estimated menu tracking •{" "}
                {user.healthy_streak_days || 1}-day streak
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate("nutrition")}
              className="font-label text-label-md text-primary hover:underline inline-flex items-center gap-1"
            >
              <span>Open Meal Planner</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-gutter-md">
            <div className="rounded-md bg-primary-soft p-gutter-md flex flex-col gap-gutter-xs">
              <span className="font-label text-label-md text-on-primary-soft">Protein Intake</span>
              <span className="font-mono text-headline-md text-primary tabular-nums">
                {proteinLogged.toFixed(1)}g / {proteinTarget}g
              </span>
              <div className="w-full h-1.5 rounded-full bg-surface-container-lowest overflow-hidden mt-0.5">
                <div className="h-full bg-primary rounded-full" style={{ width: `${pctProtein}%` }} />
              </div>
              <span className="font-body text-body-sm text-on-primary-soft">{proteinLeft}g left for daily target</span>
            </div>

            <div className="rounded-md bg-surface-container-low p-gutter-md flex flex-col gap-gutter-xs">
              <span className="font-label text-label-md text-on-surface-variant">Energy Balance</span>
              <span className="font-mono text-headline-md text-on-surface tabular-nums">
                {energyConsumed.toLocaleString("en-IN")} kcal
              </span>
              <span className="font-body text-body-sm text-on-surface-variant">
                Daily cap ₹{user.daily_budget_inr || 350} • {user.routine_mode || "standard"}
              </span>
            </div>

            <div className="rounded-md bg-secondary-soft p-gutter-md flex flex-col gap-gutter-xs">
              <span className="font-label text-label-md text-on-secondary-soft">Lunch Budget</span>
              <span className="font-mono text-headline-md text-secondary tabular-nums">
                ₹{lunchPrice} / ₹{user.budget_max}
              </span>
              <span className="font-body text-body-sm text-on-secondary-soft">
                {firstOrder && firstOrder.discount > 0
                  ? `₹${firstOrder.discount} saved via circle`
                  : "Group orders unlock 10% off"}
              </span>
            </div>
          </div>
        </div>

        <div className="lg:col-span-4 h-full rounded-lg bg-surface-container-low border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
          <div className="flex flex-col gap-gutter-sm">
            <div className="flex items-center justify-between gap-gutter-sm">
              <div className="flex items-center gap-gutter-sm">
                <span className="w-9 h-9 rounded-full bg-secondary text-on-secondary flex items-center justify-center shrink-0">
                  <Sparkles className="w-4 h-4" />
                </span>
                <div>
                  <h2 className="font-headline text-title-lg text-on-surface">NutriCircle AI</h2>
                  <p className="font-body text-body-sm text-on-surface-variant">Intent-routed assistant</p>
                </div>
              </div>
            </div>
            <p className="font-body text-body-md text-on-surface leading-relaxed">{aiReply}</p>
          </div>

          <div className="flex flex-col gap-gutter-sm">
            <div className="flex flex-wrap gap-1.5">
              {QUICK_AI_PROMPTS.map((q) => (
                <button
                  key={q}
                  type="button"
                  disabled={aiBusy}
                  onClick={() => submitOrchestrate(q)}
                  className="px-2.5 py-1 rounded-full bg-surface-container-lowest border border-outline-variant font-label text-label-sm text-on-surface-variant hover:border-primary hover:text-primary transition-colors duration-state-change"
                >
                  {q}
                </button>
              ))}
            </div>
            <form onSubmit={handleAsk} className="flex items-center gap-gutter-xs">
              <input
                type="text"
                value={aiQuery}
                onChange={(e) => setAiQuery(e.target.value)}
                placeholder={`Ask AI: veg under ₹${user.budget_max}...`}
                className="flex-1 min-w-0 rounded-full bg-surface-container-lowest border border-outline-variant px-3 py-1.5 font-body text-body-sm text-on-surface"
              />
              <button
                type="submit"
                disabled={aiBusy}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full bg-primary text-on-primary font-label text-label-sm hover:bg-primary-container transition-colors duration-state-change shrink-0"
              >
                <Send className="w-3 h-3" />
                <span>{aiBusy ? "..." : "Ask"}</span>
              </button>
            </form>

            <div className="flex flex-wrap gap-gutter-sm">
              <button
                type="button"
                onClick={() => onNavigate("nutrition")}
                className="inline-flex items-center justify-center px-gutter-md py-2 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container transition-colors duration-state-change"
              >
                Compare 2 Dishes
              </button>
              <button
                type="button"
                onClick={() => onNavigate("group")}
                className="inline-flex items-center justify-center px-gutter-md py-2 rounded-full bg-surface-container-lowest border border-outline-variant text-on-surface font-label text-label-md hover:bg-surface-container transition-colors duration-state-change"
              >
                Join Group Cart
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Row 2: Personalized Food Recommendation Cards (Stitch Equal Height Grid) */}
      <section className="flex flex-col gap-gutter-md">
        <div className="flex items-center justify-between gap-gutter-sm">
          <div>
            <h2 className="font-headline text-headline-md text-on-surface">Recommended for Your Lunch</h2>
            <p className="font-body text-body-sm text-on-surface-variant">
              Ranked by nutrition suitability, ₹{user.budget_max} budget, and deterministic allergen safety
            </p>
          </div>
          <button
            type="button"
            onClick={() => onNavigate("nutrition")}
            className="font-label text-label-md text-primary hover:underline shrink-0"
          >
            See all {recs.length} safe matches
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg items-stretch">
          {recs.slice(0, 3).map((dish, idx) => (
            <article
              key={dish.item_id}
              className="h-full rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-md flex flex-col justify-between gap-gutter-md"
            >
              <div className="flex flex-col gap-gutter-sm">
                <img
                  src={dishImageSrc(dish)}
                  alt={dish.name}
                  className="w-full h-44 object-cover rounded-md bg-surface-container-low"
                />
                <div className="flex items-start justify-between gap-gutter-sm">
                  <div className="min-w-0">
                    <h3 className="font-headline text-title-lg text-on-surface line-clamp-1">{dish.name}</h3>
                    <p className="font-body text-body-sm text-on-surface-variant truncate">
                      {dish.restaurant_name} • {dish.cuisine}
                    </p>
                  </div>
                  <span className="font-mono text-mono-md text-primary tabular-nums shrink-0">₹{dish.price_inr}</span>
                </div>
                <div className="flex flex-wrap gap-gutter-xs">
                  <span
                    className={`px-2 py-0.5 rounded font-label text-label-sm ${
                      dish.nutrition_source === "verified_menu"
                        ? "bg-primary-soft text-on-primary-soft"
                        : "bg-secondary-soft text-on-secondary-soft"
                    }`}
                  >
                    {dish.nutrition_source === "verified_menu" ? "Verified" : "Estimated"}{" "}
                    {dish.protein_g ?? "?"}g Protein
                  </span>
                  <span className="px-2 py-0.5 rounded bg-surface-container-low text-on-surface-variant font-label text-label-sm tabular-nums">
                    {dish.calories ?? "?"} kcal
                  </span>
                  {dish.protein_per_100_inr !== undefined && (
                    <span className="px-2 py-0.5 rounded bg-surface-variant text-on-primary-soft font-mono text-mono-sm tabular-nums">
                      {dish.protein_per_100_inr}g/₹100
                    </span>
                  )}
                </div>
              </div>

              <div className="flex items-center justify-between pt-gutter-sm border-t border-outline-variant">
                <span className="font-mono text-mono-sm text-primary tabular-nums">
                  {Math.round(dish.score * 100)}% Match
                </span>
                <button
                  type="button"
                  onClick={() => onAddToOrder(dish)}
                  className={`inline-flex items-center gap-1 px-gutter-md py-2 rounded-full font-label text-label-md transition-colors duration-state-change ${
                    idx === 2
                      ? "bg-secondary text-on-secondary hover:opacity-90"
                      : "bg-primary text-on-primary hover:bg-primary-container"
                  }`}
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add to Order</span>
                </button>
              </div>
            </article>
          ))}
        </div>
      </section>

      {/* Row 3: Circles, Active Group Order, CampusFest */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
        {/* Circles Summary */}
        <div className="lg:col-span-4 h-full rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
          <div className="flex flex-col gap-gutter-sm">
            <div className="flex items-center justify-between">
              <h2 className="font-headline text-title-lg text-on-surface">Your Circles</h2>
              <button
                type="button"
                onClick={() => onNavigate("circles")}
                className="font-label text-label-md text-primary hover:underline"
              >
                Explore
              </button>
            </div>
            {circles.slice(0, 2).map((c) => {
              const joined = Boolean((c as CircleMatch & { is_joined?: boolean }).is_joined);
              return (
                <button
                  key={c.circle_id}
                  type="button"
                  onClick={() => onNavigate("circles")}
                  className="text-left rounded-md bg-surface-container-low hover:bg-surface-container p-gutter-md flex items-center justify-between transition-colors duration-state-change"
                >
                  <div className="min-w-0 pr-2">
                    <p className="font-title text-title-md text-on-surface truncate">{c.name}</p>
                    <p className="font-body text-body-sm text-on-surface-variant truncate">
                      {joined ? "Joined" : "Recommended"} • {c.campus || "Campus"}
                    </p>
                  </div>
                  <span className="font-mono text-mono-sm text-primary tabular-nums shrink-0">
                    {Math.round(c.match_score * 100)}%
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Active Group Order */}
        <div className="lg:col-span-4 h-full rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
          <div className="flex flex-col gap-gutter-sm">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-headline text-title-lg text-on-surface">Active Group Order</h2>
              <span className="px-2.5 py-0.5 rounded-full bg-secondary-soft text-on-secondary-soft font-label text-label-sm tabular-nums">
                {memberCount} joined
              </span>
            </div>
            {firstOrder ? (
              <>
                <p className="font-title text-title-md text-on-surface">
                  {firstOrder.restaurant || firstOrder.restaurant_name} • {firstOrder.status.toUpperCase()}
                </p>
                <p className="font-body text-body-sm text-on-surface-variant tabular-nums">
                  Subtotal ₹{firstOrder.subtotal} • Group offer -₹{firstOrder.discount}
                </p>
                <p className="font-mono text-headline-md text-primary tabular-nums">Est. ₹{firstOrder.final_total} total</p>
              </>
            ) : (
              <p className="font-body text-body-md text-on-surface-variant">
                Start a shared hostel cart to unlock 10% group savings at ₹500+.
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={() => onNavigate("group")}
            className="w-full py-2.5 px-gutter-md rounded-full bg-secondary text-on-secondary font-label text-label-md text-center hover:opacity-90 transition-colors duration-state-change"
          >
            Review Group Order
          </button>
        </div>

        {/* CampusFest AI */}
        <div className="lg:col-span-4 h-full rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
          <div className="flex flex-col gap-gutter-sm">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-headline text-title-lg text-on-surface">CampusFest AI</h2>
              <span className="px-2.5 py-0.5 rounded-full bg-primary-soft text-on-primary-soft font-label text-label-sm uppercase">
                {topEvent ? `${topEvent.verification_status} Event` : "Discover"}
              </span>
            </div>
            <img
              src="/assets/campusfest-banner.jpg"
              alt={topEvent ? topEvent.title : "CampusFest courtyard stalls"}
              className="w-full h-24 object-cover rounded-md bg-primary-soft"
            />
            {topEvent ? (
              <>
                <p className="font-title text-title-md text-on-surface">{topEvent.title}</p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  {topEvent.location} • {topEvent.food_stalls?.length || 0} stalls mapped
                </p>
              </>
            ) : (
              <p className="font-body text-body-sm text-on-surface-variant">
                Explore campus festivals and verified peanut-safe stalls.
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={() => onNavigate("campusfest")}
            className="w-full py-2.5 px-gutter-md rounded-full border border-outline-variant bg-surface-container-low text-on-surface font-label text-label-md text-center hover:bg-surface-container transition-colors duration-state-change"
          >
            Discover Fest Stalls
          </button>
        </div>
      </section>
    </div>
  );
};
