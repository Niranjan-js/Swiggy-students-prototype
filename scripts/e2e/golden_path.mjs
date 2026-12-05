import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const BASE_URL = process.env.E2E_BASE_URL || "http://127.0.0.1:8000";
const EDGE_PATH = process.env.EDGE_EXE || "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const SCREENS_DIR = path.resolve("docs/screens");
fs.mkdirSync(SCREENS_DIR, { recursive: true });

function assert(cond, msg) {
  if (!cond) throw new Error(`ASSERTION FAILED: ${msg}`);
}

async function main() {
  const browser = await chromium.launch({
    executablePath: EDGE_PATH,
    headless: true,
    args: ["--no-sandbox", "--disable-gpu"],
  });

  const errors = [];
  const ctxA = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const ctxB = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const pageA = await ctxA.newPage();
  const pageB = await ctxB.newPage();

  let allowConflict409 = false;
  for (const [label, page] of [["A", pageA], ["B", pageB]]) {
    page.on("pageerror", (err) => errors.push(`[page${label} pageerror] ${err.message}`));
    page.on("console", (msg) => {
      if (msg.type() === "error") {
        const txt = msg.text();
        if (allowConflict409 && txt.includes("409")) return;
        errors.push(`[page${label} console.error] ${txt}`);
      }
    });
    page.on("response", (res) => {
      if (res.status() >= 400) {
        if (allowConflict409 && res.status() === 409 && res.url().includes("/vote")) return;
        errors.push(`[page${label} HTTP ${res.status()}] ${res.url()}`);
      }
    });
  }

  try {
    // 1. Check initial Stitch Dashboard auto-load + zero horizontal overflow
    await pageA.goto(BASE_URL, { waitUntil: "networkidle" });
    await pageA.waitForSelector('h2:has-text("Today\'s Nutrition Summary")');
    const dashMetrics = await pageA.evaluate(() => ({
      scrollW: document.documentElement.scrollWidth,
      innerW: window.innerWidth,
      bodyTextLen: document.body.innerText.trim().length,
      imgsLoaded: Array.from(document.querySelectorAll("img")).every((img) => img.complete && img.naturalWidth > 0),
    }));
    assert(dashMetrics.scrollW <= dashMetrics.innerW, `Desktop overflow: ${dashMetrics.scrollW} > ${dashMetrics.innerW}`);
    assert(dashMetrics.imgsLoaded, "Some images failed to load on desktop dashboard");
    await pageA.screenshot({ path: path.join(SCREENS_DIR, "01_dashboard_desktop.png"), fullPage: false });

    // 2. Register Student A & set Peanuts allergy -> Nutrition AI excluded check
    const ts = Date.now();
    const emailA = `e2e_a_${ts}@campus.edu`;
    const emailB = `e2e_b_${ts}@campus.edu`;
    const nameA = `Aarav E2E ${ts}`;
    const nameB = `Meera E2E ${ts}`;

    await pageA.click("#logout-btn");
    await pageA.click("#tab-register");
    await pageA.fill('#auth-form input[name="full_name"]', nameA);
    await pageA.fill('#auth-form input[name="campus"]', "IIT North Campus");
    await pageA.fill('#auth-form input[name="email"]', emailA);
    await pageA.fill('#auth-form input[name="password"]', "StrongPass!2026");
    await pageA.click('#auth-form button[type="submit"]');
    await pageA.waitForSelector('h2:has-text("Today\'s Nutrition Summary")');

    await pageA.click('aside [data-nav="nutrition"]');
    await pageA.click("#toggle-pref-editor");
    await pageA.selectOption('#pref-form select[name="diet_type"]', "vegetarian");
    await pageA.fill('#pref-form input[name="budget_max"]', "150");
    await pageA.fill('#pref-form input[name="allergies"]', "peanuts");
    await pageA.click('#pref-form button[type="submit"]');
    await pageA.waitForSelector('text=No peanuts (Hard Filter)');
    await pageA.waitForSelector('text=Spicy Peanut Satay Tofu Bowl');
    await pageA.screenshot({ path: path.join(SCREENS_DIR, "02_nutrition_excluded.png"), fullPage: false });

    // 3. Student A joins circle; Student B registers in Context B & joins same circle
    await pageA.click('aside [data-nav="circles"]');
    await pageA.click('[data-join-circle="circle_veggie"]');
    await pageA.waitForSelector("#chat-input");

    await pageB.goto(BASE_URL, { waitUntil: "networkidle" });
    await pageB.click("#logout-btn");
    await pageB.click("#tab-register");
    await pageB.fill('#auth-form input[name="full_name"]', nameB);
    await pageB.fill('#auth-form input[name="campus"]', "IIT North Campus");
    await pageB.fill('#auth-form input[name="email"]', emailB);
    await pageB.fill('#auth-form input[name="password"]', "StrongPass!2026");
    await pageB.click('#auth-form button[type="submit"]');
    await pageB.waitForSelector('h2:has-text("Today\'s Nutrition Summary")');
    await pageB.click('aside [data-nav="circles"]');
    await pageB.click('[data-join-circle="circle_veggie"]');
    await pageB.waitForSelector("#chat-input");
    await pageB.waitForTimeout(400);

    // Live WebSocket chat from A -> visible in B
    const wsMessage = `Live WS check ${ts}: let's order paneer bowls!`;
    await pageA.fill("#chat-input", wsMessage);
    await pageA.click('#chat-form button[type="submit"]');
    await pageB.waitForSelector(`text=${wsMessage}`, { timeout: 8000 });
    await pageB.screenshot({ path: path.join(SCREENS_DIR, "03_circles_ws_chat_user_b.png"), fullPage: false });

    // Create poll in Circle, vote once, verify duplicate vote rejected (409)
    await pageA.fill('#create-poll-form input[name="question"]', `E2E Poll ${ts}`);
    await pageA.fill('#create-poll-form input[name="options"]', "Paneer Rice Bowl, Soya Protein Pulao");
    await pageA.click('#create-poll-form button[type="submit"]');
    await pageA.waitForSelector(`text=E2E Poll ${ts}`);
    await pageA.locator('[data-vote-poll]').first().click();
    await pageA.waitForSelector('text=Vote Recorded!');

    allowConflict409 = true;
    await pageA.locator('[data-vote-poll]').first().click();
    await pageA.waitForSelector('text=Vote rejected', { timeout: 6000 });
    allowConflict409 = false;

    // 4. 2-user Group Order -> both ready -> confirm -> celebration modal -> reward ledger
    await pageA.click('aside [data-nav="group"]');
    await pageA.selectOption('#new-go-form select[name="restaurant_id"]', "rest_greenbowl");
    await pageA.click('#new-go-form button[type="submit"]');
    await pageA.waitForSelector("#invite-member-form");

    // Invite Student B from campus directory dropdown
    const optionBVal = await pageA.evaluate((targetName) => {
      const sel = document.querySelector('#invite-member-form select[name="user_id"]');
      if (!sel) return null;
      const opt = Array.from(sel.options).find((o) => o.textContent.includes(targetName));
      return opt ? opt.value : null;
    }, nameB);
    assert(optionBVal, `Could not find ${nameB} in invite dropdown`);
    await pageA.selectOption('#invite-member-form select[name="user_id"]', optionBVal);
    await pageA.click('#invite-member-form button[type="submit"]');
    await pageA.waitForSelector('text=Participants (2 Students)');

    // User A adds 3x item and marks ready
    await pageA.fill('#add-go-item-form input[name="quantity"]', "3");
    await pageA.click('#add-go-item-form button[type="submit"]');
    await pageA.waitForSelector("#toggle-ready-btn");
    await pageA.click("#toggle-ready-btn");
    await pageA.waitForTimeout(300);

    // User B opens Group Order, adds item, marks ready
    await pageB.click('aside [data-nav="group"]');
    await pageB.waitForSelector("#add-go-item-form");
    await pageB.fill('#add-go-item-form input[name="quantity"]', "2");
    await pageB.click('#add-go-item-form button[type="submit"]');
    await pageB.waitForSelector("#toggle-ready-btn");
    await pageB.click("#toggle-ready-btn");
    await pageB.waitForTimeout(300);

    // User A switches away/back to Group Order so Student B's ready state refreshes
    await pageA.click('aside [data-nav="rewards"]');
    await pageA.click('aside [data-nav="group"]');
    await pageA.waitForTimeout(300);
    const confirmBtn = pageA.locator("#confirm-go-btn");
    await confirmBtn.click();
    await pageA.waitForSelector('[role="dialog"]:has-text("Order Confirmed")', { timeout: 10000 });
    await pageA.screenshot({ path: path.join(SCREENS_DIR, "04_group_order_celebration.png"), fullPage: false });

    // Close modal & check Reward AI ledger
    await pageA.click('#cheer-close-btn');
    await pageA.click('aside [data-nav="rewards"]');
    await pageA.waitForSelector('text=group_order_organized');

    // 5. CampusFest & Mobile 390x844
    await pageA.click('aside [data-nav="campusfest"]');
    await pageA.waitForSelector('text=Organizer Demand Forecast');
    await pageA.screenshot({ path: path.join(SCREENS_DIR, "05_campusfest.png"), fullPage: false });

    await pageA.setViewportSize({ width: 390, height: 844 });
    await pageA.locator('[data-nav="dashboard"]:visible').first().click();
    await pageA.waitForTimeout(300);
    const mobileMetrics = await pageA.evaluate(() => ({
      scrollW: document.documentElement.scrollWidth,
      innerW: window.innerWidth,
    }));
    assert(mobileMetrics.scrollW <= mobileMetrics.innerW, `Mobile overflow: ${mobileMetrics.scrollW} > ${mobileMetrics.innerW}`);
    await pageA.screenshot({ path: path.join(SCREENS_DIR, "06_mobile_dashboard.png"), fullPage: false });

    assert(errors.length === 0, `Browser errors captured:\n${errors.join("\n")}`);
    console.log("PLAYWRIGHT E2E GOLDEN PATH PASSED WITH 0 ERRORS & 6 SCREENSHOTS.");
  } finally {
    await ctxA.close();
    await ctxB.close();
    await browser.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
