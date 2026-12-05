import React, { useEffect, useState } from "react";
import { AlertTriangle, Check, Plus, ShieldCheck, SlidersHorizontal, ThumbsUp, X } from "lucide-react";
import { api } from "../api/client";
import type { DishRec, ExcludedDish, UserMe } from "../types";
import { dishImageSrc } from "../utils/media";

interface NutritionViewProps {
  user: UserMe;
  recs: DishRec[];
  excluded: ExcludedDish[];
  onRefreshAll: () => Promise<void>;
  onUpdateRecs: (recs: DishRec[], excluded: ExcludedDish[], aiSource?: string) => void;
  onAddToOrder: (dish: DishRec) => void;
  notify: (msg: string, tone?: "ok" | "err" | "warn") => void;
}

export const NutritionView: React.FC<NutritionViewProps> = ({
  user,
  recs,
  excluded,
  onUpdateRecs,
  onRefreshAll,
  onAddToOrder,
  notify,
}) => {
  const [showPrefEditor, setShowPrefEditor] = useState(false);
  const [dietType, setDietType] = useState(user.diet_type || "vegetarian");
  const [budgetMax, setBudgetMax] = useState(String(user.budget_max || 150));
  const [dailyBudget, setDailyBudget] = useState(String(user.daily_budget_inr || 350));
  const [allergiesText, setAllergiesText] = useState(
    (user.allergies || []).map((a) => a.ingredient).join(", ")
  );
  const [routineMode, setRoutineMode] = useState(user.routine_mode || "standard");
  const [mealTimingProfile, setMealTimingProfile] = useState(user.meal_timing_profile || "standard");
  const [hostelOrPg, setHostelOrPg] = useState(user.hostel_or_pg || "");
  const [allowCrossCollege, setAllowCrossCollege] = useState(Boolean(user.allow_cross_college_circles));
  const [budgetMode, setBudgetMode] = useState(false);

  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [compareResult, setCompareResult] = useState<Record<string, unknown> | null>(null);
  const [mealPlan, setMealPlan] = useState<{
    meals: Array<Record<string, unknown>>;
    daily_totals: Record<string, unknown>;
  } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setDietType(user.diet_type || "vegetarian");
    setBudgetMax(String(user.budget_max || 150));
    setDailyBudget(String(user.daily_budget_inr || 350));
    setAllergiesText((user.allergies || []).map((a) => a.ingredient).join(", "));
    setRoutineMode(user.routine_mode || "standard");
    setMealTimingProfile(user.meal_timing_profile || "standard");
    setHostelOrPg(user.hostel_or_pg || "");
    setAllowCrossCollege(Boolean(user.allow_cross_college_circles));
  }, [user]);

  useEffect(() => {
    api
      .getMealPlan(Number(user.daily_budget_inr || 350))
      .then((res) => setMealPlan(res))
      .catch(() => null);
  }, [user.daily_budget_inr, recs.length]);

  const handleSavePrefs = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const parsedAllergies = allergiesText
        .split(",")
        .map((s) => s.trim().toLowerCase())
        .filter(Boolean)
        .map((ingredient) => ({ ingredient, severity: "severe" }));

      await api.updatePreferences({
        diet_type: dietType,
        budget_min: Math.max(40, Math.round(Number(budgetMax) * 0.5)),
        budget_max: Number(budgetMax),
        daily_budget_inr: Number(dailyBudget),
        allergies: parsedAllergies,
        routine_mode: routineMode,
        meal_timing_profile: mealTimingProfile as "early_bird" | "standard" | "night_owl",
        hostel_or_pg: hostelOrPg || undefined,
        allow_cross_college_circles: allowCrossCollege,
        protein_preference: user.protein_preference || "higher",
        primary_goal: user.primary_goal || "balanced",
      });
      await onRefreshAll();
      setShowPrefEditor(false);
      notify("Preferences & hard allergen filters updated!");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to save preferences", "err");
    } finally {
      setBusy(false);
    }
  };

  const handleRerunRec = async (newRoutine: string, newBudgetMode: boolean) => {
    setRoutineMode(newRoutine);
    setBudgetMode(newBudgetMode);
    setBusy(true);
    try {
      const res = await api.recommendFood({
        routine_mode: newRoutine,
        budget_mode: newBudgetMode,
        rank_by: newBudgetMode ? "protein_per_rupee" : "score",
        top_k: 9,
      });
      onUpdateRecs(res.recommendations, res.excluded_items, res.ai_source);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Recommendation update failed", "err");
    } finally {
      setBusy(false);
    }
  };

  const handleCompare = async () => {
    const ids = compareIds.length >= 2 ? compareIds : recs.slice(0, 3).map((r) => r.item_id);
    if (ids.length < 2) return;
    try {
      const res = await api.compareDishes(ids);
      setCompareResult(res);
      notify(`Compared ${ids.length} safe dishes!`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Compare failed", "err");
    }
  };

  const handleMealPlan = async () => {
    try {
      const res = await api.getMealPlan(Number(dailyBudget) || 320);
      setMealPlan(res);
      notify("Generated full-day balanced meal plan!");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Meal plan failed", "err");
    }
  };

  const handleThumbsUp = async (dish: DishRec) => {
    try {
      await api.logFeedback(dish.item_id, "thumbs_up", 5);
      notify(`Feedback saved for ${dish.name} (Stage-2 bounded delta applied).`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Could not log feedback", "err");
    }
  };

  const allergyLabel =
    user.allergies && user.allergies.length
      ? `No ${user.allergies.map((a) => a.ingredient).join(", ")} (Hard Filter)`
      : "No allergens configured";

  const comparisonRows: Array<Record<string, unknown>> =
    compareResult && Array.isArray(compareResult.items) && compareResult.items.length > 0
      ? (compareResult.items as Array<Record<string, unknown>>)
      : (compareIds.length >= 2
          ? recs.filter((r) => compareIds.includes(r.item_id))
          : recs.slice(0, 3)
        ).map((r) => ({
          item_id: r.item_id,
          name: r.name,
          price_inr: r.price_inr,
          protein_g: r.protein_g ?? "?",
          calories: r.calories ?? "?",
          protein_per_100_inr: r.protein_per_100_inr,
          nutrition_source: r.nutrition_source,
        }));

  const sortedExcluded = [...excluded].sort((a, b) => {
    const aAl = a.reason.toLowerCase().includes("allergen") ? 0 : 1;
    const bAl = b.reason.toLowerCase().includes("allergen") ? 0 : 1;
    return aAl - bAl;
  });

  return (
    <div className="flex flex-col gap-gutter-xl">
      {/* Stitch Section 1: Active Nutrition & Allergy Profile */}
      <section className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
        <div className="flex flex-wrap items-center justify-between gap-gutter-md">
          <div>
            <h2 className="font-headline text-title-lg text-on-surface">Active Nutrition &amp; Allergy Profile</h2>
            <p className="font-body text-body-sm text-on-surface-variant">
              Stage-1 hard constraints filter allergens, cross-contact &amp; diet before AI ranking
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-gutter-sm">
            <button
              id="toggle-pref-editor"
              type="button"
              onClick={() => setShowPrefEditor((v) => !v)}
              className="inline-flex items-center gap-1.5 px-gutter-md py-2 rounded-full bg-surface-container-low border border-outline-variant font-label text-label-md text-on-surface hover:bg-surface-container transition-colors duration-state-change"
            >
              <SlidersHorizontal className="w-3.5 h-3.5" />
              <span>Edit Preferences</span>
            </button>
            <button
              type="button"
              onClick={handleCompare}
              className="px-gutter-md py-2 rounded-full border border-primary bg-primary-soft text-on-primary-soft font-label text-label-md hover:opacity-90 transition-colors duration-state-change"
            >
              Compare {compareIds.length >= 2 ? compareIds.length : Math.min(3, recs.length)} Dishes
            </button>
            <button
              type="button"
              onClick={handleMealPlan}
              className="px-gutter-md py-2 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container transition-colors duration-state-change"
            >
              Refresh Daily Plan
            </button>
          </div>
        </div>

        {/* Active Stitch Profile Pills */}
        <div className="flex flex-wrap items-center gap-gutter-sm">
          <span className="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full bg-primary-soft border border-primary text-on-primary-soft font-label text-label-md capitalize">
            <Check className="w-4 h-4 text-primary" />
            <span>{user.diet_type}</span>
          </span>
          <span className="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full bg-primary-soft border border-primary text-on-primary-soft font-label text-label-md capitalize">
            <Check className="w-4 h-4 text-primary" />
            <span>{user.protein_preference} Protein</span>
          </span>
          <span className="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full bg-secondary-soft border border-secondary text-on-secondary-soft font-label text-label-md">
            <span>Budget ≤ ₹{user.budget_max}</span>
          </span>
          <span className="inline-flex items-center gap-gutter-xs pl-gutter-md pr-gutter-sm py-2 rounded-full bg-error-container text-on-error-container font-label text-label-md">
            <ShieldCheck className="w-4 h-4" />
            <span>{allergyLabel}</span>
            <button
              type="button"
              aria-label="Edit allergen filters"
              onClick={() => setShowPrefEditor(true)}
              className="inline-flex items-center justify-center w-5 h-5 rounded-full hover:bg-surface-container-lowest"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </span>
        </div>

        {/* Routine Mode & Budget Value Strip */}
        <div className="flex flex-wrap items-center gap-gutter-xs pt-gutter-sm border-t border-outline-variant">
          <span className="font-label text-label-sm text-on-surface-variant mr-1">Routine Mode:</span>
          {["standard", "exam_week", "gym_day", "late_night", "mess_closed"].map((mode) => (
            <button
              key={mode}
              type="button"
              disabled={busy}
              onClick={() => handleRerunRec(mode, budgetMode)}
              className={`px-3 py-1.5 rounded-full font-label text-label-sm capitalize transition-colors duration-state-change ${
                routineMode === mode
                  ? "bg-primary text-on-primary"
                  : "bg-surface-container-low text-on-surface-variant border border-outline-variant"
              }`}
            >
              {mode.replace("_", " ")}
            </button>
          ))}
          <button
            type="button"
            disabled={busy}
            onClick={() => handleRerunRec(routineMode, !budgetMode)}
            className={`ml-auto px-3 py-1.5 rounded-full font-label text-label-sm transition-colors duration-state-change ${
              budgetMode
                ? "bg-secondary text-on-secondary"
                : "bg-surface-container-low border border-outline-variant text-on-surface"
            }`}
          >
            Budget Mode (Protein / ₹100): {budgetMode ? "ON" : "OFF"}
          </button>
        </div>

        {/* Interactive Preference Drawer */}
        {showPrefEditor && (
          <form
            id="pref-form"
            onSubmit={handleSavePrefs}
            className="mt-gutter-xs rounded-md bg-surface-container-low border border-primary p-gutter-md grid grid-cols-1 md:grid-cols-3 gap-gutter-md"
          >
            <div>
              <label className="block font-label text-label-sm text-on-surface-variant mb-1">Diet Type</label>
              <select
                name="diet_type"
                value={dietType}
                onChange={(e) => setDietType(e.target.value)}
                className="w-full px-3 py-2 rounded-md border border-outline-variant text-body-md bg-surface-container-lowest"
              >
                <option value="vegan">Vegan</option>
                <option value="vegetarian">Vegetarian</option>
                <option value="eggetarian">Eggetarian</option>
                <option value="non_vegetarian">Non-Vegetarian</option>
              </select>
            </div>
            <div>
              <label className="block font-label text-label-sm text-on-surface-variant mb-1">
                Per-Meal Budget Cap (₹)
              </label>
              <input
                name="budget_max"
                type="number"
                value={budgetMax}
                onChange={(e) => setBudgetMax(e.target.value)}
                className="w-full px-3 py-2 rounded-md border border-outline-variant text-body-md bg-surface-container-lowest"
              />
            </div>
            <div>
              <label className="block font-label text-label-sm text-on-surface-variant mb-1">
                Allergies (comma separated)
              </label>
              <input
                name="allergies"
                type="text"
                value={allergiesText}
                onChange={(e) => setAllergiesText(e.target.value)}
                placeholder="e.g. peanuts, dairy"
                className="w-full px-3 py-2 rounded-md border border-outline-variant text-body-md bg-surface-container-lowest"
              />
            </div>
            <div>
              <label className="block font-label text-label-sm text-on-surface-variant mb-1">
                Daily Food Budget (₹)
              </label>
              <input
                name="daily_budget_inr"
                type="number"
                value={dailyBudget}
                onChange={(e) => setDailyBudget(e.target.value)}
                className="w-full px-3 py-2 rounded-md border border-outline-variant text-body-md bg-surface-container-lowest"
              />
            </div>
            <div>
              <label className="block font-label text-label-sm text-on-surface-variant mb-1">Hostel / PG Block</label>
              <input
                name="hostel_or_pg"
                type="text"
                value={hostelOrPg}
                onChange={(e) => setHostelOrPg(e.target.value)}
                placeholder="e.g. North Hostel Block A"
                className="w-full px-3 py-2 rounded-md border border-outline-variant text-body-md bg-surface-container-lowest"
              />
            </div>
            <div>
              <label className="block font-label text-label-sm text-on-surface-variant mb-1">
                Campus Clock Profile
              </label>
              <select
                name="meal_timing_profile"
                value={mealTimingProfile}
                onChange={(e) => setMealTimingProfile(e.target.value)}
                className="w-full px-3 py-2 rounded-md border border-outline-variant text-body-md bg-surface-container-lowest"
              >
                <option value="early_bird">Early Bird (7AM Classes &amp; Mess)</option>
                <option value="standard">Standard College Schedule</option>
                <option value="night_owl">Night Owl (Late Library &amp; 2AM Fuel)</option>
              </select>
            </div>
            <div className="flex items-center gap-2 pt-5">
              <input
                id="cross-college-opt"
                type="checkbox"
                checked={allowCrossCollege}
                onChange={(e) => setAllowCrossCollege(e.target.checked)}
                className="rounded border-outline-variant"
              />
              <label htmlFor="cross-college-opt" className="font-body text-body-sm text-on-surface">
                Allow opt-in Cross-College circles
              </label>
            </div>
            <div className="md:col-span-3 flex justify-end gap-2">
              <button
                type="submit"
                disabled={busy}
                className="px-gutter-lg py-2 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container transition-colors duration-state-change"
              >
                {busy ? "Saving..." : "Save & Re-Filter Meals"}
              </button>
            </div>
          </form>
        )}
      </section>

      {/* Stitch Section 2: Dish Comparison (8 cols) + Excluded Items (4 cols) */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
        <div className="lg:col-span-8 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-headline text-title-lg text-on-surface">Dish Nutrition Comparison</h2>
            <span className="font-label text-label-sm text-primary">
              {comparisonRows.length} safe matches compared
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-outline-variant">
                  <th className="py-3 font-label text-label-md text-on-surface-variant">Dish</th>
                  <th className="py-3 font-label text-label-md text-on-surface-variant">Price</th>
                  <th className="py-3 font-label text-label-md text-on-surface-variant">Protein</th>
                  <th className="py-3 font-label text-label-md text-on-surface-variant">Calories</th>
                  <th className="py-3 font-label text-label-md text-on-surface-variant">Prot/₹100</th>
                  <th className="py-3 font-label text-label-md text-on-surface-variant">Data Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant">
                {comparisonRows.map((it) => (
                  <tr key={String(it.item_id)}>
                    <td className="py-3 font-title text-title-md text-on-surface pr-3">{String(it.name)}</td>
                    <td className="py-3 font-mono text-mono-md text-on-surface tabular-nums pr-3">
                      ₹{String(it.price_inr)}
                    </td>
                    <td className="py-3 font-mono text-mono-md text-primary tabular-nums pr-3">
                      {String(it.protein_g)}g
                    </td>
                    <td className="py-3 font-mono text-mono-md text-on-surface tabular-nums pr-3">
                      {String(it.calories)} kcal
                    </td>
                    <td className="py-3 font-mono text-mono-sm text-secondary tabular-nums pr-3">
                      {it.protein_per_100_inr !== undefined ? `${String(it.protein_per_100_inr)}g` : "—"}
                    </td>
                    <td className="py-3">
                      <span
                        className={`px-2 py-0.5 rounded font-label text-label-sm ${
                          it.nutrition_source === "verified_menu"
                            ? "bg-primary-soft text-on-primary-soft"
                            : "bg-secondary-soft text-on-secondary-soft"
                        }`}
                      >
                        {it.nutrition_source === "verified_menu" ? "Verified" : "Estimated"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="lg:col-span-4 rounded-lg bg-surface-container-low border border-outline-variant p-gutter-lg flex flex-col gap-gutter-sm">
          <div className="flex items-center gap-gutter-xs text-error">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <h2 className="font-headline text-title-lg text-on-surface">
              Excluded Items ({sortedExcluded.length})
            </h2>
          </div>
          <p className="font-body text-body-sm text-on-surface-variant">
            Deterministically blocked before AI scoring due to allergens, diet rules, missing disclosures, or budget:
          </p>
          <div className="flex flex-col gap-gutter-xs max-h-64 overflow-y-auto pr-1">
            {sortedExcluded.slice(0, 60).map((ex) => {
              const isAllergen = ex.reason.toLowerCase().includes("allergen");
              return (
                <div
                  key={ex.item_id}
                  className="rounded-md bg-surface-container-lowest border border-outline-variant p-3 flex flex-col gap-0.5"
                >
                  <p className="font-title text-title-md text-on-surface">{ex.name}</p>
                  <span className={`font-label text-label-sm ${isAllergen ? "text-error" : "text-warning"}`}>
                    {ex.reason}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Stitch Section 3: Daily Meal Plan */}
      <section className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-headline text-title-lg text-on-surface">Today&apos;s Daily Meal Plan</h2>
          {mealPlan && (
            <span className="font-mono text-mono-md text-primary tabular-nums">
              Total: ₹{String(mealPlan.daily_totals.total_price_inr)} •{" "}
              {String(mealPlan.daily_totals.total_protein_g)}g Protein •{" "}
              {String(mealPlan.daily_totals.total_calories ?? "—")} kcal
            </span>
          )}
        </div>
        {mealPlan && Array.isArray(mealPlan.meals) ? (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-gutter-md">
            {mealPlan.meals.map((m, idx) => {
              const slotLabel = String(m.meal_slot || m.slot || `meal_${idx + 1}`);
              const nested = m.recommended_dish as Record<string, unknown> | null | undefined;
              const rec = nested || (m.name ? m : null);
              const isHighlight = slotLabel.toLowerCase() === "lunch" || idx === 1;
              return (
                <div
                  key={slotLabel}
                  className={`rounded-md p-gutter-md flex flex-col gap-gutter-xs border ${
                    isHighlight ? "bg-primary-soft border-primary" : "bg-surface-container-low border-outline-variant"
                  }`}
                >
                  <span
                    className={`font-label text-label-sm uppercase ${
                      isHighlight ? "text-on-primary-soft" : "text-on-surface-variant"
                    }`}
                  >
                    {slotLabel} {isHighlight ? "(Recommended)" : ""}
                  </span>
                  <p className="font-title text-title-md text-on-surface">
                    {rec ? String(rec.name) : "No safe option under current slot budget"}
                  </p>
                  {rec && (
                    <p className="font-mono text-mono-sm text-primary tabular-nums">
                      ₹{String(rec.price_inr)} • {String(rec.protein_g)}g protein • {String(rec.calories ?? "—")} kcal
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        ) : (
          <p className="font-body text-body-sm text-on-surface-variant">Computing personalized safe daily plan...</p>
        )}
      </section>

      {/* Safe Dish Grid */}
      <section className="flex flex-col gap-gutter-md">
        <h2 className="font-headline text-title-lg text-on-surface">
          All Safe Recommendations ({recs.length})
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-gutter-md">
          {recs.map((dish) => {
            const checked = compareIds.includes(dish.item_id);
            return (
              <div
                key={dish.item_id}
                className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-md flex flex-col justify-between gap-gutter-sm"
              >
                <div className="flex flex-col gap-gutter-xs">
                  <img
                    src={dishImageSrc(dish)}
                    alt={dish.name}
                    className="w-full h-36 object-cover rounded-md bg-surface-container-low mb-1"
                  />
                  <div className="flex items-start justify-between gap-2">
                    <div className="font-headline text-title-md text-on-surface">{dish.name}</div>
                    <span className="px-2 py-0.5 rounded-full bg-primary-soft text-primary font-mono text-mono-sm tabular-nums shrink-0">
                      {Math.round(dish.score * 100)}%
                    </span>
                  </div>
                  <div className="font-body text-body-sm text-on-surface-variant">
                    {dish.restaurant_name} • {dish.diet_type}
                  </div>
                  <div className="font-mono text-mono-sm flex flex-wrap gap-2 pt-1 tabular-nums">
                    <span className="text-primary">₹{dish.price_inr}</span>
                    <span>{dish.protein_g ?? "?"}g P</span>
                    <span>{dish.calories ?? "?"} kcal</span>
                    {dish.protein_per_100_inr !== undefined && (
                      <span className="text-secondary">{dish.protein_per_100_inr}g/₹100</span>
                    )}
                  </div>
                  <p className="font-body text-body-sm text-on-surface-variant line-clamp-2">{dish.explanation}</p>
                </div>

                <div className="flex items-center justify-between gap-2 pt-gutter-sm border-t border-outline-variant">
                  <label className="inline-flex items-center gap-1.5 font-label text-label-sm text-on-surface-variant cursor-pointer">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() =>
                        setCompareIds((prev) =>
                          prev.includes(dish.item_id)
                            ? prev.filter((x) => x !== dish.item_id)
                            : [...prev.slice(-3), dish.item_id]
                        )
                      }
                    />
                    <span>Compare</span>
                  </label>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      title="Positive feedback"
                      onClick={() => handleThumbsUp(dish)}
                      className="p-1.5 rounded-full border border-outline-variant text-on-surface-variant hover:text-primary hover:bg-surface-container-low transition-colors duration-state-change"
                    >
                      <ThumbsUp className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => onAddToOrder(dish)}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full bg-primary text-on-primary font-label text-label-sm hover:bg-primary-container transition-colors duration-state-change"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      <span>Order</span>
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
};
