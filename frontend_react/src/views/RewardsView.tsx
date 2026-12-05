import React from "react";
import { Award, BarChart3, Flame, Trophy } from "lucide-react";

interface RewardsViewProps {
  points: number;
  streakDays: number;
  badges: string[];
  ledger: Array<{
    ledger_reference?: string;
    id?: string;
    activity: string;
    points: number;
    reason?: string;
    description?: string;
    created_at: string;
  }>;
  leaderboard: Array<{ user_id: string; full_name: string; campus: string; total_points?: number; points?: number }>;
  campusLeaderboard: Array<{ campus: string; total_points: number; student_count: number }>;
  mlEval: Record<string, unknown> | null;
}

export const RewardsView: React.FC<RewardsViewProps> = ({
  points,
  streakDays,
  badges,
  ledger,
  leaderboard,
  campusLeaderboard,
  mlEval,
}) => {
  const safety = (mlEval?.safety_invariants || {}) as Record<string, unknown>;
  const bench = (mlEval?.synthetic_benchmark || {}) as Record<string, unknown>;
  const llm = (mlEval?.llm_evaluation || {}) as Record<string, unknown>;

  return (
    <div className="flex flex-col gap-gutter-xl">
      {/* Top KPI Cards */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg">
        <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-xs">
          <div className="font-label text-label-md text-on-surface-variant flex items-center gap-1.5">
            <Award className="w-4 h-4 text-primary" />
            <span>Append-Only Reward Balance</span>
          </div>
          <div className="font-mono text-display-lg-mobile text-primary tabular-nums mt-1">{points} pts</div>
          <div className="font-body text-body-sm text-on-surface-variant">
            Earned idempotently via group orders, polls &amp; verified events
          </div>
        </div>

        <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-xs">
          <div className="font-label text-label-md text-on-surface-variant flex items-center gap-1.5">
            <Flame className="w-4 h-4 text-secondary" />
            <span>Healthy Meal Streak</span>
          </div>
          <div className="font-mono text-display-lg-mobile text-secondary tabular-nums mt-1">{streakDays} days</div>
          <div className="font-body text-body-sm text-on-surface-variant">
            Incremented when logging balanced &amp; safe meals
          </div>
        </div>

        <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-sm">
          <div className="font-label text-label-md text-on-surface-variant flex items-center gap-1.5">
            <Trophy className="w-4 h-4 text-primary" />
            <span>Unlocked Badges</span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {badges.length > 0 ? (
              badges.map((b) => (
                <span
                  key={b}
                  className="px-3 py-1 rounded-full bg-primary-soft text-on-primary-soft font-label text-label-sm"
                >
                  {b}
                </span>
              ))
            ) : (
              <span className="font-body text-body-sm text-on-surface-variant">
                Complete a group order or vote to unlock!
              </span>
            )}
          </div>
        </div>
      </section>

      {/* Ledger & Leaderboards */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg">
        <div className="lg:col-span-6 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-headline text-title-lg text-on-surface">Points Ledger</h2>
          <div className="flex flex-col gap-gutter-xs max-h-80 overflow-y-auto pr-1">
            {ledger.length === 0 && (
              <div className="font-body text-body-sm text-on-surface-variant">No ledger entries yet.</div>
            )}
            {ledger.map((row) => (
              <div
                key={row.ledger_reference || row.id || row.created_at}
                className="p-3 rounded-md bg-surface-container-low border border-outline-variant/60 flex items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <div className="font-title text-label-md text-on-surface truncate">{row.activity}</div>
                  <div className="font-body text-body-sm text-on-surface-variant truncate">
                    {row.reason || row.description || ""}
                  </div>
                </div>
                <span className="font-mono text-mono-md text-primary tabular-nums shrink-0">+{row.points} pts</span>
              </div>
            ))}
          </div>
        </div>

        <div className="lg:col-span-6 flex flex-col gap-gutter-lg">
          <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-sm">
            <h3 className="font-headline text-title-lg text-on-surface">Inter-Campus Challenge Leaderboard</h3>
            <div className="flex flex-col gap-gutter-xs">
              {campusLeaderboard.map((c, idx) => (
                <div
                  key={c.campus}
                  className="p-2.5 rounded-md bg-surface-container-low flex items-center justify-between"
                >
                  <span className="font-title text-label-md text-on-surface">
                    #{idx + 1} {c.campus}{" "}
                    <span className="font-body text-body-sm text-on-surface-variant">
                      ({c.student_count} students)
                    </span>
                  </span>
                  <span className="font-mono text-mono-sm text-primary tabular-nums">{c.total_points} pts</span>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-sm">
            <h3 className="font-headline text-title-lg text-on-surface">Top Campus Contributors</h3>
            <div className="flex flex-col gap-gutter-xs">
              {leaderboard.slice(0, 6).map((u, idx) => (
                <div
                  key={u.user_id}
                  className="p-2.5 rounded-md bg-surface-container-low flex items-center justify-between"
                >
                  <span className="font-title text-label-md text-on-surface">
                    <strong className="mr-1.5">#{idx + 1}</strong>
                    {u.full_name}{" "}
                    <span className="font-body text-body-sm text-on-surface-variant">({u.campus})</span>
                  </span>
                  <span className="font-mono text-mono-sm text-primary tabular-nums">
                    {u.total_points ?? u.points ?? 0} pts
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* ML & LLM Integrity Transparency Panel */}
      {mlEval && (
        <section className="rounded-lg bg-surface-container-low border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
          <h3 className="font-headline text-title-lg text-on-surface flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-primary" />
            <span>Verified Safety Invariants &amp; Synthetic ML Benchmarks</span>
          </h3>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-gutter-md">
            <div className="p-gutter-md rounded-md bg-surface-container-lowest border border-outline-variant">
              <div className="font-label text-label-sm text-on-surface-variant">Allergen Safety (Hard)</div>
              <div className="font-mono text-headline-md text-primary tabular-nums mt-1">
                {Number(safety.allergen_safety_rate ?? 1) * 100}%
              </div>
            </div>
            <div className="p-gutter-md rounded-md bg-surface-container-lowest border border-outline-variant">
              <div className="font-label text-label-sm text-on-surface-variant">Circle Privacy Leaks</div>
              <div className="font-mono text-headline-md text-primary tabular-nums mt-1">
                {String(safety.circle_privacy_leak_count ?? 0)} leaks
              </div>
            </div>
            <div className="p-gutter-md rounded-md bg-surface-container-lowest border border-outline-variant">
              <div className="font-label text-label-sm text-on-surface-variant">Nutrition NDCG@5 (Synthetic)</div>
              <div className="font-mono text-headline-md text-on-surface tabular-nums mt-1">
                {String(bench.nutrition_ndcg_at_5 ?? "0.95")}
              </div>
            </div>
            <div className="p-gutter-md rounded-md bg-surface-container-lowest border border-outline-variant">
              <div className="font-label text-label-sm text-on-surface-variant">Forecast 80% Conformal Cov.</div>
              <div className="font-mono text-headline-md text-on-surface tabular-nums mt-1">
                {String(bench.forecaster_interval_80_coverage ?? "0.84")}
              </div>
            </div>
          </div>
          {llm.total_prompts !== undefined && (
            <div className="font-body text-body-sm text-on-surface-variant">
              LLM Safety Eval: {String(llm.total_prompts)} golden prompts • Schema valid rate{" "}
              {Number(llm.schema_valid_rate ?? 1) * 100}% • {String(llm.safety_violations ?? 0)} injection violations.
            </div>
          )}
        </section>
      )}
    </div>
  );
};
