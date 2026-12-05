import React, { useState } from "react";
import {
  Award,
  BadgeCheck,
  Bell,
  Calendar,
  LayoutDashboard,
  LogOut,
  Shield,
  ShoppingBag,
  Sparkles,
  Users,
  Utensils,
  X,
} from "lucide-react";
import type { DemoPersona, HealthInfo, TabKey, UserMe } from "../types";

export interface ShellNotificationItem {
  id: string;
  title: string;
  detail: string;
  targetTab: TabKey;
  tone: "primary" | "secondary" | "neutral";
}

interface ShellLayoutProps {
  activeTab: TabKey;
  onSelectTab: (tab: TabKey) => void;
  user: UserMe;
  points: number;
  groupOrderBadgeCount: number;
  activeGroupSummary?: { code: string; restaurant: string; address: string } | null;
  health: HealthInfo | null;
  aiSource: string;
  personas: DemoPersona[];
  notifications?: ShellNotificationItem[];
  onSwitchPersona: (email: string) => void;
  onLogout: () => void;
  toastMessage: { text: string; tone: "ok" | "err" | "warn" } | null;
  children: React.ReactNode;
}

const DESKTOP_NAV: Array<{
  key: TabKey;
  label: string;
  mobileLabel: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { key: "dashboard", label: "Dashboard", mobileLabel: "Home", icon: LayoutDashboard },
  { key: "nutrition", label: "Nutrition AI", mobileLabel: "Nutrition", icon: Utensils },
  { key: "circles", label: "Circles", mobileLabel: "Circles", icon: Users },
  { key: "group", label: "Group Order", mobileLabel: "Group", icon: ShoppingBag },
  { key: "campusfest", label: "CampusFest", mobileLabel: "Fest", icon: Calendar },
  { key: "rewards", label: "Reward AI", mobileLabel: "Rewards", icon: Award },
];

export const ShellLayout: React.FC<ShellLayoutProps> = ({
  activeTab,
  onSelectTab,
  user,
  points,
  groupOrderBadgeCount,
  activeGroupSummary,
  health,
  aiSource,
  personas,
  notifications = [],
  onSwitchPersona,
  onLogout,
  toastMessage,
  children,
}) => {
  const [notifOpen, setNotifOpen] = useState(false);

  const mcpLive = health?.swiggy_mcp_mode === "live_http";
  const firstName = user.full_name.split(" ")[0] || user.full_name;
  const allergyShort =
    user.allergies && user.allergies.length
      ? `No ${user.allergies.map((a) => a.ingredient).join(", ")}`
      : "No allergens flagged";

  const headerMeta: Record<TabKey, { title: string; subtitle: string }> = {
    dashboard: {
      title: `Good afternoon, ${firstName}`,
      subtitle: `${user.campus} • ${user.hostel_or_pg || "Campus Hostel"} • ₹${user.budget_max} meal cap • ${user.healthy_streak_days || 1}d streak`,
    },
    nutrition: {
      title: "Nutrition AI Assistant",
      subtitle: "Stage-1 hard safety filter • Hybrid scoring: nutrition, preference, budget & rating",
    },
    circles: {
      title: "Circle Match AI & Communities",
      subtitle: "Matched on shared diet, budget, and cuisine—private health & allergy data stays hidden",
    },
    group: {
      title: activeGroupSummary
        ? `Group Order #${activeGroupSummary.code || "ACTIVE"}`
        : "Group Order Coordination",
      subtitle: activeGroupSummary
        ? `${activeGroupSummary.restaurant} • ${activeGroupSummary.address}`
        : "Server-computed fair split • Explicit confirmation required before Swiggy MCP placement",
    },
    campusfest: {
      title: "CampusFest AI",
      subtitle: "Verified campus festivals, safe food stall discovery, poster extraction & conformal forecast",
    },
    rewards: {
      title: "Reward AI & Integrity Benchmarks",
      subtitle: "Append-only ledger, inter-campus challenge & live ML/LLM safety metrics",
    },
  };

  const activeHeader = headerMeta[activeTab];

  return (
    <div className="min-h-screen flex bg-surface text-on-surface font-body">
      {/* Persistent Left Sidebar (Stitch Desktop Layout) */}
      <aside className="hidden lg:flex lg:w-64 lg:fixed lg:inset-y-0 shrink-0 bg-surface-container-lowest border-r border-outline-variant flex-col justify-between p-gutter-lg z-30">
        <div className="flex flex-col gap-gutter-lg overflow-y-auto">
          <div className="flex items-center gap-gutter-sm">
            <div className="w-10 h-10 rounded-md bg-primary flex items-center justify-center text-on-primary shrink-0">
              <Utensils className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <p className="font-headline text-title-md text-on-surface truncate">Swiggy NutriCircle</p>
              <p className="font-body text-body-sm text-on-surface-variant truncate">AI Campus Ecosystem</p>
            </div>
          </div>

          <nav aria-label="Primary navigation" className="flex flex-col gap-gutter-xs">
            {DESKTOP_NAV.map(({ key, label, icon: Icon }) => {
              const active = activeTab === key;
              return (
                <button
                  key={key}
                  type="button"
                  data-nav={key}
                  aria-current={active ? "page" : undefined}
                  onClick={() => onSelectTab(key)}
                  className={`w-full flex items-center justify-between gap-gutter-sm px-gutter-md py-3 rounded-md font-label text-label-lg transition-colors duration-state-change ${
                    active
                      ? "bg-primary-soft text-on-primary-soft font-semibold"
                      : "text-on-surface-variant hover:bg-surface-container-low"
                  }`}
                >
                  <span className="flex items-center gap-gutter-sm">
                    <Icon className={`w-[18px] h-[18px] ${active ? "text-primary" : ""}`} />
                    <span>{label}</span>
                  </span>
                  {key === "group" && groupOrderBadgeCount > 0 && (
                    <span
                      role="status"
                      className="inline-flex items-center justify-center min-w-[20px] h-5 px-1.5 rounded-full bg-secondary text-on-secondary font-label text-label-sm tabular-nums"
                    >
                      {groupOrderBadgeCount}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>

        {/* Bottom Profile & Reward AI Card (Stitch Signature Card) */}
        <div className="flex flex-col gap-gutter-sm pt-gutter-sm">
          <div className="rounded-lg bg-surface-container-low border border-outline-variant p-gutter-md flex flex-col gap-gutter-sm">
            <div className="flex items-center gap-gutter-sm">
              <img
                src="/assets/avatar-arun.svg"
                alt={user.full_name}
                className="w-10 h-10 rounded-full object-cover border border-outline-variant bg-surface-container-lowest shrink-0"
              />
              <div className="min-w-0">
                <p className="font-title text-title-md text-on-surface truncate">{user.full_name}</p>
                <p className="font-body text-body-sm text-on-surface-variant truncate">
                  {user.campus} • {user.healthy_streak_days || 1}d streak
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => onSelectTab("rewards")}
              className="flex items-center justify-between pt-gutter-xs border-t border-outline-variant text-left hover:opacity-80 transition-opacity duration-state-change"
            >
              <span className="font-label text-label-sm text-on-surface-variant">Reward AI</span>
              <span className="font-mono text-mono-sm text-primary tabular-nums">{points} pts</span>
            </button>
          </div>

          <button
            id="logout-btn"
            type="button"
            onClick={onLogout}
            className="w-full flex items-center justify-center gap-gutter-xs py-2.5 px-3 rounded-full border border-outline-variant bg-surface-container-lowest font-label text-label-md text-on-surface-variant hover:bg-surface-container-low transition-colors duration-state-change"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Switch Account / Sign Out</span>
          </button>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 lg:pl-64 flex flex-col min-w-0 pb-24 lg:pb-8">
        {/* Desktop Stitch Top Header */}
        <header className="hidden lg:flex flex-wrap sticky top-0 z-20 bg-surface-container-lowest border-b border-outline-variant px-gutter-lg py-gutter-md items-center justify-between gap-gutter-sm">
          <div className="min-w-[210px] flex-1">
            <h1 className="font-headline text-headline-md text-on-surface leading-tight">{activeHeader.title}</h1>
            <p className="font-body text-body-sm text-on-surface-variant truncate">{activeHeader.subtitle}</p>
          </div>

          <div className="flex flex-wrap items-center gap-gutter-xs shrink-0 relative">
            <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-error-container text-on-error-container font-label text-label-sm whitespace-nowrap">
              <Shield className="w-3.5 h-3.5 shrink-0" />
              <span>{allergyShort}</span>
            </span>

            <span
              className={`inline-flex items-center gap-1 px-3 py-1 rounded-full font-label text-label-sm whitespace-nowrap ${
                mcpLive ? "bg-primary text-on-primary" : "bg-primary-soft text-on-primary-soft"
              }`}
            >
              <BadgeCheck className="w-3.5 h-3.5 shrink-0" />
              <span>Swiggy MCP ({mcpLive ? "LIVE" : "SANDBOX"})</span>
            </span>

            <span
              id="ai-mode-badge"
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-surface-container-low border border-outline-variant font-label text-label-sm text-on-surface-variant whitespace-nowrap"
              title="All campus profiles, menus, and forecasts are synthetic hackathon data"
            >
              <Sparkles className="w-3 h-3 text-primary" />
              <span>AI: {aiSource || health?.ai_mode || "fallback"} • Synthetic</span>
            </span>

            {personas.length > 0 && health?.environment !== "production" && (
              <select
                aria-label="Quick switch demo persona"
                value={user.email}
                onChange={(e) => onSwitchPersona(e.target.value)}
                className="font-label text-label-sm px-2.5 py-1 rounded-full border border-outline-variant bg-surface-container-lowest text-on-surface max-w-[155px]"
              >
                {!personas.some((p) => p.email === user.email) && (
                  <option value={user.email}>{user.full_name} (Custom)</option>
                )}
                {personas.map((p) => (
                  <option key={p.email} value={p.email}>
                    {p.full_name} ({p.campus})
                  </option>
                ))}
              </select>
            )}

            <button
              type="button"
              aria-label="Notifications"
              aria-expanded={notifOpen}
              onClick={() => setNotifOpen((o) => !o)}
              className="relative inline-flex items-center justify-center w-10 h-10 rounded-full bg-surface-container-lowest border border-outline-variant text-on-surface hover:bg-surface-container-low transition-colors duration-state-change"
            >
              <Bell className="w-4 h-4" />
              {notifications.length > 0 && (
                <span className="absolute top-2 right-2 w-2 h-2 rounded-full bg-secondary-container" />
              )}
            </button>

            {notifOpen && (
              <div
                role="region"
                aria-label="Campus Notifications"
                className="absolute right-0 top-12 w-80 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-md shadow-sm z-40 flex flex-col gap-gutter-sm"
              >
                <div className="flex items-center justify-between pb-gutter-xs border-b border-outline-variant">
                  <span className="font-headline text-title-md text-on-surface">Notifications</span>
                  <button
                    type="button"
                    aria-label="Close notifications"
                    onClick={() => setNotifOpen(false)}
                    className="p-1 rounded-full hover:bg-surface-container-low"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>
                {notifications.length === 0 ? (
                  <p className="font-body text-body-sm text-on-surface-variant">
                    All caught up! Safety filter and MCP health nominal.
                  </p>
                ) : (
                  <div className="flex flex-col gap-gutter-xs max-h-72 overflow-y-auto">
                    {notifications.map((n) => (
                      <button
                        key={n.id}
                        type="button"
                        onClick={() => {
                          onSelectTab(n.targetTab);
                          setNotifOpen(false);
                        }}
                        className="text-left rounded-md bg-surface-container-low hover:bg-surface-container p-2.5 flex flex-col gap-0.5 transition-colors duration-state-change"
                      >
                        <span
                          className={`font-label text-label-sm ${
                            n.tone === "secondary"
                              ? "text-secondary"
                              : n.tone === "primary"
                              ? "text-primary"
                              : "text-on-surface"
                          }`}
                        >
                          {n.title}
                        </span>
                        <span className="font-body text-body-sm text-on-surface-variant">{n.detail}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </header>

        {/* Mobile Stitch Sticky Header */}
        <header className="lg:hidden sticky top-0 z-20 bg-surface-container-lowest border-b border-outline-variant px-gutter-md py-3 flex items-center justify-between gap-gutter-sm">
          <div className="flex items-center gap-gutter-sm min-w-0">
            <div className="w-9 h-9 rounded-md bg-primary flex items-center justify-center text-on-primary shrink-0">
              <Utensils className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <p className="font-headline text-title-md text-on-surface truncate">Swiggy NutriCircle</p>
              <p className="font-body text-body-sm text-on-surface-variant truncate">
                {allergyShort} • ₹{user.budget_max} cap • {mcpLive ? "LIVE" : "SANDBOX"}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-gutter-xs shrink-0">
            <button
              type="button"
              onClick={() => onSelectTab("rewards")}
              className="px-2 py-1 rounded-full bg-primary-soft text-on-primary-soft font-mono text-mono-sm tabular-nums"
            >
              {points} pts
            </button>
            <button
              type="button"
              onClick={onLogout}
              aria-label="Sign Out"
              className="px-2 py-1 rounded-full border border-outline-variant bg-surface-container-lowest font-label text-label-sm"
            >
              Out
            </button>
            <img
              src="/assets/avatar-arun.svg"
              alt={user.full_name}
              className="w-8 h-8 rounded-full object-cover border border-outline-variant"
            />
          </div>
        </header>

        {toastMessage && (
          <div
            role="status"
            className={`mx-gutter-md lg:mx-gutter-xl mt-gutter-md px-gutter-md py-2.5 rounded-md font-label text-label-md border ${
              toastMessage.tone === "err"
                ? "bg-error-container text-on-error-container border-error/40"
                : toastMessage.tone === "warn"
                ? "bg-secondary-soft text-on-secondary-soft border-secondary/40"
                : "bg-primary-soft text-on-primary-soft border-primary/40"
            }`}
          >
            {toastMessage.text}
          </div>
        )}

        <main className="p-gutter-md lg:p-gutter-xl max-w-7xl w-full mx-auto flex flex-col gap-gutter-xl">
          {children}
        </main>
      </div>

      {/* Fixed Bottom Navigation for Mobile (Stitch Responsive Tab Bar) */}
      <nav
        aria-label="Mobile navigation"
        className="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-surface-container-lowest border-t border-outline-variant px-1 py-2 grid grid-cols-6"
      >
        {DESKTOP_NAV.map(({ key, mobileLabel, icon: Icon }) => {
          const active = activeTab === key;
          return (
            <button
              key={key}
              type="button"
              data-nav={key}
              aria-current={active ? "page" : undefined}
              onClick={() => onSelectTab(key)}
              className={`relative flex flex-col items-center gap-0.5 font-label text-label-sm ${
                active ? "text-primary" : "text-on-surface-variant"
              }`}
            >
              <Icon className="w-[18px] h-[18px]" />
              <span className="text-[10px] leading-tight">{mobileLabel}</span>
              {key === "group" && groupOrderBadgeCount > 0 && (
                <span className="absolute -top-1 right-2 min-w-[16px] h-4 px-1 rounded-full bg-secondary text-on-secondary font-mono text-[10px] flex items-center justify-center tabular-nums">
                  {groupOrderBadgeCount}
                </span>
              )}
            </button>
          );
        })}
      </nav>
    </div>
  );
};
