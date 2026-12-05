import React, { useEffect, useState } from "react";
import { Calendar, CheckCircle, MapPin, Sparkles, TrendingUp } from "lucide-react";
import { api } from "../api/client";
import type { CampusEvent, ForecastResult, UserMe } from "../types";

interface CampusFestViewProps {
  user: UserMe;
  events: CampusEvent[];
  onRefreshEvents: () => Promise<void>;
  onNavigateToGroup?: () => void;
  onAiUsed: (source: string) => void;
  notify: (msg: string, tone?: "ok" | "err" | "warn") => void;
}

export const CampusFestView: React.FC<CampusFestViewProps> = ({
  user,
  events,
  onRefreshEvents,
  onNavigateToGroup,
  onAiUsed,
  notify,
}) => {
  const [posterText, setPosterText] = useState("");
  const [extractedPreview, setExtractedPreview] = useState<Record<string, unknown> | null>(null);
  const [forecast, setForecast] = useState<ForecastResult | null>(null);

  const [dayOfWeek, setDayOfWeek] = useState(5);
  const [mealSlot, setMealSlot] = useState("lunch");
  const [eventFlag, setEventFlag] = useState(true);
  const [festivalFlag, setFestivalFlag] = useState(true);
  const [examFlag, setExamFlag] = useState(false);
  const [messClosedFlag, setMessClosedFlag] = useState(false);
  const [rainFlag, setRainFlag] = useState(false);

  const runForecast = async (overrides: Partial<Record<string, unknown>> = {}) => {
    try {
      const payload = {
        day_of_week: dayOfWeek,
        hour: mealSlot === "breakfast" ? 9 : mealSlot === "lunch" ? 13 : mealSlot === "snack" ? 17 : 20,
        meal_slot: mealSlot,
        event_flag: eventFlag,
        festival_flag: festivalFlag,
        exam_week_flag: examFlag,
        mess_closed_flag: messClosedFlag,
        rain_flag: rainFlag,
        ...overrides,
      };
      const res = await api.forecastDemand(payload);
      setForecast(res);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Forecast failed", "err");
    }
  };

  useEffect(() => {
    runForecast();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleRsvp = async (evId: string) => {
    try {
      await api.joinEvent(evId);
      await onRefreshEvents();
      notify("RSVP confirmed for event! +15 Reward AI points logged.");
    } catch (err) {
      notify(err instanceof Error ? err.message : "RSVP error", "err");
    }
  };

  const handleVerify = async (evId: string, status: "verified" | "rejected") => {
    try {
      await api.verifyEvent(evId, status);
      await onRefreshEvents();
      notify(`Event ${status}!`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Organizer/Admin role required to verify events", "err");
    }
  };

  const handleExtractPoster = async (e: React.FormEvent) => {
    e.preventDefault();
    if (posterText.trim().length < 10) return;
    try {
      const res = await api.extractEventPoster(posterText, user.campus || "IIT North Campus");
      setExtractedPreview(res.extracted_event);
      if (res.ai_source) onAiUsed(res.ai_source);
      notify("Poster extracted into unverified 'proposed' draft (requires organizer review).");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Poster extraction failed", "err");
    }
  };

  const handlePublishProposed = async () => {
    if (!extractedPreview) return;
    try {
      const now = new Date();
      const end = new Date(now.getTime() + 48 * 3600 * 1000);
      await api.createEvent({
        title: String(extractedPreview.title || "Campus Pop-Up"),
        description: String(extractedPreview.description || ""),
        location: String(extractedPreview.location || "Campus Quad"),
        campus: user.campus || "IIT North Campus",
        start_time: now.toISOString(),
        end_time: end.toISOString(),
        source_name: "Poster AI Draft Submission",
        food_stalls: [],
      });
      setExtractedPreview(null);
      setPosterText("");
      await onRefreshEvents();
      notify("Submitted as 'proposed' event awaiting organizer approval!");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Event creation failed", "err");
    }
  };

  const featuredEvent = events.find((e) => e.verification_status === "verified") || events[0] || null;
  const maxPredOrders = Math.max(
    1,
    ...(forecast?.category_predictions || []).map((c) => Number(c.predicted_orders || 0))
  );

  return (
    <div className="flex flex-col gap-gutter-xl">
      {/* Stitch Featured Verified Event Hero Banner */}
      {featuredEvent && (
        <section className="rounded-lg bg-surface-container-lowest border border-outline-variant overflow-hidden grid grid-cols-1 lg:grid-cols-12">
          <div className="lg:col-span-5 bg-primary-soft">
            <img
              src="/assets/campusfest-banner.jpg"
              alt={featuredEvent.title}
              decoding="sync"
              loading="eager"
              className="w-full h-full min-h-[250px] object-cover"
            />
          </div>
          <div className="lg:col-span-7 p-gutter-lg lg:p-gutter-xl flex flex-col justify-between gap-gutter-md">
            <div className="flex flex-col gap-gutter-sm">
              <div className="flex flex-wrap items-center gap-gutter-sm">
                <span className="px-2.5 py-1 rounded bg-primary-soft text-on-primary-soft font-label text-label-sm">
                  {featuredEvent.verification_status === "verified"
                    ? "Verified by Student Council"
                    : "Proposed Campus Event"}
                </span>
                <span className="font-body text-body-sm text-on-surface-variant">
                  {featuredEvent.location} • {featuredEvent.campus}
                </span>
              </div>
              <h2 className="font-headline text-display-lg-mobile lg:text-headline-lg text-on-surface">
                {featuredEvent.title}
              </h2>
              <p className="font-body text-body-md text-on-surface-variant">{featuredEvent.description}</p>
            </div>
            <div className="flex flex-wrap items-center gap-gutter-md">
              <button
                type="button"
                onClick={() => handleRsvp(featuredEvent.id)}
                className="px-gutter-lg py-3 rounded-full bg-secondary text-on-secondary font-label text-label-md hover:opacity-90 transition-colors duration-state-change"
              >
                RSVP Event (+15 pts)
              </button>
              {onNavigateToGroup && (
                <button
                  type="button"
                  onClick={onNavigateToGroup}
                  className="px-gutter-lg py-3 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container transition-colors duration-state-change"
                >
                  Join Event Group Order
                </button>
              )}
              <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
                {featuredEvent.food_stalls?.length || 0} food stalls mapped
              </span>
            </div>
          </div>
        </section>
      )}

      {/* Stitch Events & Safe Stalls Grid */}
      <section className="flex flex-col gap-gutter-md">
        <div className="flex items-center justify-between">
          <h2 className="font-headline text-headline-md text-on-surface flex items-center gap-2">
            <Calendar className="w-5 h-5 text-primary" />
            <span>Verified &amp; Proposed Campus Events</span>
          </h2>
          <span className="font-mono text-mono-sm text-on-surface-variant">{events.length} events</span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-lg">
          {events.map((ev) => (
            <div
              key={ev.id}
              className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md"
            >
              <div className="flex flex-col gap-gutter-sm">
                <div className="flex items-start justify-between gap-2">
                  <div className="font-headline text-title-lg text-on-surface">{ev.title}</div>
                  <span
                    className={`px-2.5 py-0.5 rounded-full font-label text-label-sm uppercase shrink-0 ${
                      ev.verification_status === "verified"
                        ? "bg-primary-soft text-on-primary-soft"
                        : ev.verification_status === "proposed"
                        ? "bg-secondary-soft text-on-secondary-soft"
                        : "bg-error-container text-on-error-container"
                    }`}
                  >
                    {ev.verification_status}
                  </span>
                </div>
                <div className="font-body text-body-sm text-on-surface-variant flex items-center gap-1">
                  <MapPin className="w-3.5 h-3.5 shrink-0" />
                  <span>
                    {ev.location} • {ev.campus} • {ev.source_name}
                  </span>
                </div>
                <p className="font-body text-body-md text-on-surface">{ev.description}</p>
                {ev.food_stalls?.length > 0 && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-xs pt-1">
                    {ev.food_stalls.map((st, idx) => (
                      <div
                        key={idx}
                        className="rounded-md bg-surface-container-low p-3 flex flex-col gap-0.5 border border-outline-variant/60"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-title text-label-md text-on-surface truncate">{st.name}</span>
                          <span className="font-mono text-mono-sm text-primary tabular-nums">₹{st.price_inr}</span>
                        </div>
                        <span className="font-label text-label-sm text-primary">Allergen-tagged stall</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2 pt-gutter-sm border-t border-outline-variant">
                <button
                  type="button"
                  onClick={() => handleRsvp(ev.id)}
                  className="px-gutter-md py-2 rounded-full bg-primary text-on-primary font-label text-label-sm hover:bg-primary-container transition-colors duration-state-change"
                >
                  RSVP Event
                </button>
                {(user.role === "organizer" || user.role === "admin") && ev.verification_status === "proposed" && (
                  <button
                    type="button"
                    onClick={() => handleVerify(ev.id, "verified")}
                    className="inline-flex items-center gap-1 px-gutter-md py-2 rounded-full border border-primary text-primary font-label text-label-sm hover:bg-primary-soft"
                  >
                    <CheckCircle className="w-3.5 h-3.5" />
                    <span>Approve &amp; Verify</span>
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Bottom Stitch Row: Poster AI Extractor (5 cols) + Conformal Demand Forecast (7 cols) */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
        <div className="lg:col-span-5 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
          <div className="flex flex-col gap-gutter-sm">
            <h3 className="font-headline text-title-lg text-on-surface flex items-center gap-1.5">
              <Sparkles className="w-4 h-4 text-secondary" />
              <span>AI Poster Event Extractor</span>
            </h3>
            <p className="font-body text-body-sm text-on-surface-variant">
              Paste campus notices or WhatsApp flyers — extracted events always start unverified (status: proposed).
            </p>
            <form onSubmit={handleExtractPoster} className="flex flex-col gap-gutter-sm">
              <textarea
                rows={4}
                value={posterText}
                onChange={(e) => setPosterText(e.target.value)}
                placeholder="Paste campus fest notice or food stall WhatsApp flyer..."
                className="w-full p-3 rounded-md border border-outline-variant bg-surface-container-low font-body text-body-sm"
              />
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="submit"
                  className="px-gutter-md py-2 rounded-full bg-secondary text-on-secondary font-label text-label-md hover:opacity-90"
                >
                  Extract Unverified Draft
                </button>
                <button
                  type="button"
                  onClick={() =>
                    setPosterText(
                      "E-Summit Midnight Food Bazaar at OAT Lawn tonight 8PM-2AM: Chaat Corner, Filter Kaapi & High-Protein Rolls Rs 80-130. Coordinated by Student Cultural Board."
                    )
                  }
                  className="px-gutter-md py-2 rounded-full border border-outline-variant bg-surface-container-low font-label text-label-sm text-on-surface-variant hover:border-primary hover:text-primary"
                >
                  Load Sample Club Flyer
                </button>
              </div>
            </form>
          </div>

          {extractedPreview && (
            <div className="p-gutter-md rounded-md bg-secondary-soft border border-secondary/40 flex flex-col gap-2">
              <div className="font-title text-label-md text-on-surface">
                Draft Title: {String(extractedPreview.title)} (status: proposed)
              </div>
              <div className="font-body text-body-sm text-on-surface-variant">
                Location: {String(extractedPreview.location)}
              </div>
              <button
                type="button"
                onClick={handlePublishProposed}
                className="self-start px-gutter-md py-1.5 rounded-full bg-primary text-on-primary font-label text-label-sm"
              >
                Submit Proposal for Organizer Review
              </button>
            </div>
          )}
        </div>

        <div className="lg:col-span-7 rounded-lg bg-surface-container-low border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-headline text-title-lg text-on-surface flex items-center gap-2">
              <TrendingUp className="w-4 h-4 text-primary" />
              <span>Organizer Demand Forecast</span>
            </h3>
            <span className="px-2.5 py-0.5 rounded-full bg-surface-container-lowest border border-outline-variant font-mono text-mono-sm text-on-surface-variant">
              Synthetic Model ({forecast?.model_used || "extra_trees"})
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-gutter-sm bg-surface-container-lowest p-3 rounded-md border border-outline-variant">
            <select
              aria-label="Day of week"
              value={dayOfWeek}
              onChange={(e) => {
                const v = Number(e.target.value);
                setDayOfWeek(v);
                runForecast({ day_of_week: v });
              }}
              className="px-2.5 py-1.5 rounded-full border border-outline-variant bg-surface-container-low font-label text-label-sm"
            >
              {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d, idx) => (
                <option key={d} value={idx}>
                  {d}
                </option>
              ))}
            </select>
            <select
              aria-label="Meal slot"
              value={mealSlot}
              onChange={(e) => {
                const v = e.target.value;
                setMealSlot(v);
                runForecast({ meal_slot: v });
              }}
              className="px-2.5 py-1.5 rounded-full border border-outline-variant bg-surface-container-low font-label text-label-sm capitalize"
            >
              {["breakfast", "lunch", "snack", "dinner"].map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            {[
              ["Fest/Event", eventFlag, (b: boolean) => { setEventFlag(b); runForecast({ event_flag: b }); }],
              ["Festival", festivalFlag, (b: boolean) => { setFestivalFlag(b); runForecast({ festival_flag: b }); }],
              ["Exam Week", examFlag, (b: boolean) => { setExamFlag(b); runForecast({ exam_week_flag: b }); }],
              ["Hostel Mess Closed (+22%)", messClosedFlag, (b: boolean) => { setMessClosedFlag(b); runForecast({ mess_closed_flag: b }); }],
              ["Rain", rainFlag, (b: boolean) => { setRainFlag(b); runForecast({ rain_flag: b }); }],
            ].map(([label, val, setter]) => (
              <label key={String(label)} className="inline-flex items-center gap-1.5 font-label text-label-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(val)}
                  onChange={(e) => (setter as (v: boolean) => void)(e.target.checked)}
                />
                <span>{String(label)}</span>
              </label>
            ))}
          </div>

          {forecast && (
            <div className="flex flex-col gap-gutter-sm">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-sm">
                {forecast.category_predictions.map((c) => {
                  const pct = Math.max(8, Math.round((Number(c.predicted_orders) / maxPredOrders) * 100));
                  return (
                    <div
                      key={c.category}
                      className="rounded-md bg-surface-container-lowest border border-outline-variant p-3 flex flex-col gap-1.5"
                    >
                      <div className="flex justify-between items-center">
                        <span className="font-title text-title-md text-on-surface">{c.category}</span>
                        <span className="font-mono text-mono-md text-primary tabular-nums">
                          {c.predicted_orders} orders
                        </span>
                      </div>
                      <div className="w-full h-1.5 rounded-full bg-surface-container-low overflow-hidden">
                        <div className="h-full bg-primary rounded-full" style={{ width: `${pct}%` }} />
                      </div>
                      <div className="font-body text-body-sm text-on-surface-variant tabular-nums">
                        80% Conformal Band: {c.lower_80} – {c.upper_80}
                      </div>
                    </div>
                  );
                })}
              </div>
              <p className="font-body text-body-sm text-on-surface-variant">
                Interval method: {forecast.confidence_or_uncertainty.method}. {forecast.data_limitations[0]}
              </p>
            </div>
          )}
        </div>
      </section>
    </div>
  );
};
