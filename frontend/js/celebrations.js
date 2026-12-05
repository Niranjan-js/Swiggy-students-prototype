/**
 * Celebration & Cheer Engine for Swiggy NutriCircle AI
 * - 60fps Canvas confetti & food-party particles
 * - Synthesized Web Audio major-chord chime
 * - Crisp SVG toast notifications & full "Order Confirmed!" celebration modal
 */

import { icon } from "/static/js/icons.js";

export const cheerState = {
  muted: false,
};

export function playCheerSound(kind = "order") {
  if (cheerState.muted) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const notes =
      kind === "order"
        ? [523.25, 659.25, 783.99, 1046.5]
        : [587.33, 739.99, 880.0];

    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(freq, ctx.currentTime + idx * 0.075);
      gain.gain.setValueAtTime(0.001, ctx.currentTime + idx * 0.075);
      gain.gain.exponentialRampToValueAtTime(0.09, ctx.currentTime + idx * 0.075 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + idx * 0.075 + 0.35);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(ctx.currentTime + idx * 0.075);
      osc.stop(ctx.currentTime + idx * 0.075 + 0.38);
    });
  } catch {
    // ignore autoplay blocks
  }
}

export function launchConfetti({ intensity = "big" } = {}) {
  const canvas = document.getElementById("cheer-canvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  canvas.width = window.innerWidth;
  canvas.height = window.innerHeight;

  const colors = ["#006030", "#1B7A43", "#FE7119", "#A04100", "#F59E0B", "#E9F4E7"];
  const emojis = ["🥗", "🍛", "🎉", "✨", "🌿", "🔥"];
  const count = intensity === "big" ? 130 : 48;

  const particles = Array.from({ length: count }, (_, i) => {
    const fromLeft = i % 2 === 0;
    const originX = intensity === "big" ? (fromLeft ? canvas.width * 0.2 : canvas.width * 0.8) : canvas.width * 0.5;
    const originY = intensity === "big" ? canvas.height * 0.55 : canvas.height * 0.35;
    const angle = Math.random() * Math.PI - Math.PI * 0.5 + (fromLeft ? 0.35 : -0.35);
    const speed = (intensity === "big" ? 8 : 5) + Math.random() * 10;
    return {
      x: originX + (Math.random() - 0.5) * 60,
      y: originY + (Math.random() - 0.5) * 40,
      vx: Math.sin(angle) * speed * (Math.random() > 0.5 ? 1 : -1) + (Math.random() - 0.5) * 6,
      vy: -Math.abs(Math.cos(angle) * speed) - 4 - Math.random() * 5,
      size: 6 + Math.random() * 7,
      color: colors[i % colors.length],
      emoji: i % 11 === 0 ? emojis[i % emojis.length] : null,
      rot: Math.random() * Math.PI * 2,
      vRot: (Math.random() - 0.5) * 0.2,
      alpha: 1,
    };
  });

  let frame = 0;
  function tick() {
    frame += 1;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    let alive = 0;
    for (const p of particles) {
      p.x += p.vx;
      p.y += p.vy;
      p.vy += 0.36;
      p.vx *= 0.99;
      p.rot += p.vRot;
      if (frame > 75) p.alpha -= 0.02;
      if (p.alpha <= 0 || p.y > canvas.height + 40) continue;
      alive += 1;

      ctx.save();
      ctx.globalAlpha = Math.max(0, p.alpha);
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rot);
      if (p.emoji) {
        ctx.font = "20px sans-serif";
        ctx.fillText(p.emoji, -10, 8);
      } else {
        ctx.fillStyle = p.color;
        ctx.fillRect(-p.size / 2, -p.size / 3, p.size, p.size * 0.65);
      }
      ctx.restore();
    }
    if (alive > 0 && frame < 190) {
      requestAnimationFrame(tick);
    } else {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
    }
  }
  requestAnimationFrame(tick);
}

export function showCheerToast({ title, subtitle = "", tone = "success", icon: iconName = "celebration" }) {
  const host = document.getElementById("toast-host");
  if (!host) return;
  const palette =
    tone === "error"
      ? "bg-error-container border-error text-on-error-container"
      : tone === "orange"
        ? "bg-secondary-soft border-secondary text-on-secondary-soft"
        : "bg-primary-soft border-primary text-on-primary-soft";

  const card = document.createElement("div");
  card.className = `animate-toast-in pointer-events-auto rounded-lg border px-4 py-3 shadow-lg flex items-start gap-3 max-w-sm ${palette}`;
  card.innerHTML = `
    <span class="mt-0.5">${icon(iconName, "w-5 h-5")}</span>
    <div class="min-w-0 flex-1">
      <p class="font-title text-title-md"></p>
      ${subtitle ? `<p class="font-body text-body-sm mt-0.5"></p>` : ""}
    </div>
  `;
  card.querySelector("p.font-title").textContent = title;
  if (subtitle) card.querySelector("p.font-body").textContent = subtitle;

  host.appendChild(card);
  setTimeout(() => {
    card.style.opacity = "0";
    card.style.transition = "opacity 220ms ease-out";
    setTimeout(() => card.remove(), 240);
  }, 4200);
}

export function triggerMilestoneCheer(title, subtitle = "") {
  launchConfetti({ intensity: "mini" });
  playCheerSound("mini");
  showCheerToast({ title, subtitle, tone: "orange", icon: "auto_awesome" });
}

export function triggerOrderCelebration({ orderSummary, trackingData, onClose, onShareCheer }) {
  launchConfetti({ intensity: "big" });
  playCheerSound("order");

  const modalHost = document.getElementById("modal-host");
  if (!modalHost) return;

  const celebration = orderSummary.celebration || {};
  const rewardPts = orderSummary.reward_awarded?.points_earned || 35;
  const savings = Number(orderSummary.discount || 0);
  const stages = trackingData?.tracking_stages || [
    { stage: "order_confirmed", completed: true },
    { stage: "preparing_at_kitchen", completed: false },
    { stage: "out_for_delivery", completed: false },
  ];
  const stageLabels = {
    order_confirmed: "Order Confirmed",
    preparing_at_kitchen: "Kitchen Preparing",
    out_for_delivery: "Out for Delivery",
  };

  modalHost.innerHTML = `
    <div class="fixed inset-0 z-50 bg-scrim/50 flex items-center justify-center p-4" role="dialog" aria-modal="true">
      <div class="animate-cheer-pop w-full max-w-lg rounded-xl bg-surface-container-lowest border border-outline-variant p-6 lg:p-8 flex flex-col gap-5 shadow-2xl">
        <div class="flex flex-col items-center text-center gap-3">
          <div class="w-16 h-16 rounded-full bg-primary-soft border-2 border-primary flex items-center justify-center text-primary animate-pulse-ring">
            ${icon("verified", "w-8 h-8")}
          </div>
          <span class="px-3 py-1 rounded-full bg-secondary-soft text-on-secondary-soft font-label text-label-sm">
            ${orderSummary.swiggy_transaction?.mode === "live_mcp" ? "Live Swiggy MCP Confirmed" : "Swiggy Sandbox Confirmed"}
          </span>
          <h2 class="font-headline text-headline-md text-on-surface">${celebration.headline || `Order Confirmed at ${orderSummary.restaurant}!`}</h2>
          <p class="font-body text-body-md text-on-surface-variant">
            ${celebration.message || "Your group order is confirmed and heading to the kitchen!"}
          </p>
        </div>

        <div class="grid grid-cols-3 gap-3 text-center">
          <div class="rounded-md bg-primary-soft p-3">
            <p class="font-label text-label-sm text-on-primary-soft">Group Total</p>
            <p class="font-mono text-title-lg text-primary tabular-nums">₹${Number(orderSummary.final_total).toFixed(0)}</p>
          </div>
          <div class="rounded-md bg-secondary-soft p-3">
            <p class="font-label text-label-sm text-on-secondary-soft">Saved Together</p>
            <p class="font-mono text-title-lg text-secondary tabular-nums">₹${savings.toFixed(0)}</p>
          </div>
          <div class="rounded-md bg-surface-container-low p-3">
            <p class="font-label text-label-sm text-on-surface-variant">Reward AI</p>
            <p class="font-mono text-title-lg text-primary tabular-nums">+${rewardPts} pts</p>
          </div>
        </div>

        <div class="rounded-md bg-surface-container-low border border-outline-variant p-4 flex flex-col gap-3">
          <div class="flex items-center justify-between">
            <span class="font-label text-label-md text-on-surface">Live Order Tracking</span>
            <span class="font-mono text-mono-sm text-on-surface-variant">${orderSummary.external_order_ref || orderSummary.group_id.slice(0, 8)}</span>
          </div>
          <div class="grid grid-cols-3 gap-2">
            ${stages
              .map(
                (st) => `
              <div class="flex flex-col items-center gap-1 text-center">
                <div class="w-full h-2 rounded-full ${st.completed ? "bg-primary" : "bg-surface-container-highest"}"></div>
                <span class="font-label text-label-sm ${st.completed ? "text-primary" : "text-on-surface-variant"}">
                  ${stageLabels[st.stage] || st.stage}
                </span>
              </div>
            `,
              )
              .join("")}
          </div>
        </div>

        <div class="flex flex-col sm:flex-row gap-3">
          <button id="cheer-share-btn" type="button" class="flex-1 py-3 px-4 rounded-full bg-secondary text-on-secondary font-label text-label-md hover:opacity-90">
            🎉 Share Cheer in Circle
          </button>
          <button id="cheer-close-btn" type="button" class="flex-1 py-3 px-4 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container">
            Awesome, Continue!
          </button>
        </div>
      </div>
    </div>
  `;

  document.getElementById("cheer-close-btn")?.addEventListener("click", () => {
    modalHost.innerHTML = "";
    if (onClose) onClose();
  });
  document.getElementById("cheer-share-btn")?.addEventListener("click", async () => {
    if (onShareCheer) await onShareCheer();
    modalHost.innerHTML = "";
    if (onClose) onClose();
  });
}
