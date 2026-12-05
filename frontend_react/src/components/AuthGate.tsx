import React, { useState } from "react";
import { ShieldCheck, Sparkles, Users, Utensils } from "lucide-react";
import { api } from "../api/client";
import type { DemoPersona } from "../types";

interface AuthGateProps {
  personas: DemoPersona[];
  onAuthenticated: (token: string, welcomeNotice?: string) => Promise<void>;
}

export const AuthGate: React.FC<AuthGateProps> = ({ personas, onAuthenticated }) => {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("arun@campus.edu");
  const [password, setPassword] = useState("DemoPass!2026");
  const [fullName, setFullName] = useState("");
  const [campus, setCampus] = useState("IIT North Campus");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (mode === "register") {
        const res = await api.register({ email, full_name: fullName, password, campus });
        await onAuthenticated(res.access_token, `Welcome ${fullName}! Account created cleanly.`);
      } else {
        const res = await api.login({ email, password });
        await onAuthenticated(res.access_token, "Signed in successfully.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  };

  const handlePersonaClick = async (personaEmail: string, label: string) => {
    setError(null);
    setBusy(true);
    try {
      const res = await api.switchDemoPersona(personaEmail);
      await onAuthenticated(res.access_token, `Demo mode switched to ${label} (synthetic persona)`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to switch demo persona");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-surface flex items-center justify-center p-gutter-md lg:p-gutter-xl">
      <div className="max-w-5xl w-full grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg bg-surface-container-lowest border border-outline-variant rounded-lg p-gutter-lg lg:p-gutter-xl">
        <div className="lg:col-span-6 flex flex-col justify-between gap-gutter-lg">
          <div className="flex flex-col gap-gutter-md">
            <div className="flex items-center gap-gutter-sm">
              <div className="w-10 h-10 rounded-md bg-primary flex items-center justify-center text-on-primary">
                <Utensils className="w-5 h-5" />
              </div>
              <div>
                <p className="font-headline text-title-md text-on-surface">Swiggy NutriCircle AI</p>
                <p className="font-body text-body-sm text-on-surface-variant">AI Campus Ecosystem</p>
              </div>
            </div>

            <h1 className="font-headline text-display-lg-mobile lg:text-headline-lg text-on-surface">
              Eat smarter together, without risking a single allergen.
            </h1>

            <p className="font-body text-body-md text-on-surface-variant">
              Deterministic Stage-1 safety filtering (diet hierarchy, allergens, cross-contact &amp; ₹ budget),
              privacy-preserving Circle Match AI, split-fair Group Ordering, and CampusFest discovery.
            </p>

            <div className="grid grid-cols-2 gap-gutter-sm">
              <img
                src="/assets/dish-paneer-bowl.jpg"
                alt="High-protein paneer tikka rice bowl"
                className="w-full h-28 object-cover rounded-md border border-outline-variant"
              />
              <img
                src="/assets/campusfest-banner.jpg"
                alt="CampusFest evening food stalls courtyard"
                className="w-full h-28 object-cover rounded-md border border-outline-variant"
              />
            </div>

            <div className="flex flex-wrap gap-gutter-xs">
              <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-primary-soft text-on-primary-soft font-label text-label-sm">
                <ShieldCheck className="w-3.5 h-3.5 text-primary" />
                100% Allergen Safe
              </span>
              <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-secondary-soft text-on-secondary-soft font-label text-label-sm">
                <Sparkles className="w-3.5 h-3.5 text-secondary" />
                227 Synthetic Campus Dishes
              </span>
            </div>
          </div>

          <div className="bg-surface-container-low rounded-lg p-gutter-md border border-outline-variant flex flex-col gap-gutter-sm">
            <div className="flex items-center justify-between">
              <span className="font-label text-label-md text-primary flex items-center gap-1.5">
                <Users className="w-4 h-4" />
                Demo Mode — Switch Persona
              </span>
              <span className="px-2.5 py-0.5 rounded-full bg-secondary-soft text-on-secondary-soft font-label text-label-sm">
                Synthetic Data
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-xs max-h-56 overflow-y-auto pr-1">
              {personas.map((p) => (
                <button
                  key={p.email}
                  type="button"
                  disabled={busy}
                  onClick={() => handlePersonaClick(p.email, p.full_name)}
                  className="text-left p-2.5 rounded-md bg-surface-container-lowest border border-outline-variant hover:border-primary transition-colors duration-state-change"
                >
                  <div className="font-title text-label-md text-on-surface truncate">{p.full_name}</div>
                  <div className="font-body text-body-sm text-on-surface-variant truncate">
                    {p.campus} • ₹{p.budget_max}
                  </div>
                  <div className="font-label text-label-sm text-primary mt-0.5 truncate">
                    {p.diet_type} • {p.allergies.length ? `No ${p.allergies.join(", ")}` : "No allergens"}
                  </div>
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="lg:col-span-6 bg-surface-container-low border border-outline-variant rounded-lg p-gutter-lg flex flex-col justify-center">
          <div className="flex gap-gutter-xs mb-gutter-md bg-surface-container p-1 rounded-full border border-outline-variant">
            <button
              id="tab-login"
              type="button"
              onClick={() => {
                setMode("login");
                setError(null);
              }}
              className={`flex-1 py-2 font-label text-label-md rounded-full transition-colors duration-state-change ${
                mode === "login" ? "bg-surface-container-lowest text-primary" : "text-on-surface-variant"
              }`}
            >
              Sign In
            </button>
            <button
              id="tab-register"
              type="button"
              onClick={() => {
                setMode("register");
                setEmail("");
                setPassword("");
                setError(null);
              }}
              className={`flex-1 py-2 font-label text-label-md rounded-full transition-colors duration-state-change ${
                mode === "register" ? "bg-surface-container-lowest text-primary" : "text-on-surface-variant"
              }`}
            >
              Create Account
            </button>
          </div>

          <form id="auth-form" onSubmit={handleSubmit} className="flex flex-col gap-gutter-md">
            {mode === "register" && (
              <>
                <div>
                  <label className="block font-label text-label-md text-on-surface-variant mb-1">Full Name</label>
                  <input
                    name="full_name"
                    type="text"
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="e.g. Aarav Verma"
                    className="w-full px-gutter-md py-2.5 rounded-full border border-outline-variant bg-surface-container-lowest font-body text-body-md"
                  />
                </div>
                <div>
                  <label className="block font-label text-label-md text-on-surface-variant mb-1">
                    Campus / College
                  </label>
                  <input
                    name="campus"
                    type="text"
                    required
                    value={campus}
                    onChange={(e) => setCampus(e.target.value)}
                    placeholder="e.g. IIT North Campus"
                    className="w-full px-gutter-md py-2.5 rounded-full border border-outline-variant bg-surface-container-lowest font-body text-body-md"
                  />
                </div>
              </>
            )}

            <div>
              <label className="block font-label text-label-md text-on-surface-variant mb-1">Campus Email</label>
              <input
                name="email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="student@campus.edu"
                className="w-full px-gutter-md py-2.5 rounded-full border border-outline-variant bg-surface-container-lowest font-body text-body-md"
              />
            </div>

            <div>
              <label className="block font-label text-label-md text-on-surface-variant mb-1">Password</label>
              <input
                name="password"
                type="password"
                required
                minLength={mode === "register" ? 8 : 1}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Min 8 characters"
                className="w-full px-gutter-md py-2.5 rounded-full border border-outline-variant bg-surface-container-lowest font-body text-body-md"
              />
            </div>

            {error && (
              <div role="alert" className="p-3 rounded-md bg-error-container text-on-error-container font-label text-label-sm">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="w-full py-3 px-4 rounded-full bg-primary text-on-primary font-label text-label-lg hover:bg-primary-container transition-colors duration-state-change disabled:opacity-60"
            >
              {busy ? "Working..." : mode === "register" ? "Create Campus Account" : "Sign In"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
