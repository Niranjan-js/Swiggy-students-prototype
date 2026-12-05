import React, { useMemo, useState } from "react";
import { CheckCircle2, Copy, ExternalLink, Plus, Share2, ShoppingBag, UserPlus } from "lucide-react";
import { api } from "../api/client";
import type { DishRec, GroupOrder, UserMe } from "../types";

interface GroupOrderViewProps {
  user: UserMe;
  groupOrders: GroupOrder[];
  activeOrderId: string;
  onSelectOrder: (id: string) => void;
  directory: Array<{ user_id: string; id?: string; full_name: string; campus: string; diet_type?: string }>;
  catalogRecs: DishRec[];
  onRefreshOrder: (orderId?: string) => Promise<void>;
  onConfirmedCelebration: (order: GroupOrder) => void;
  notify: (msg: string, tone?: "ok" | "err" | "warn") => void;
}

const RESTAURANTS = [
  { id: "rest_greenbowl", name: "GreenBowl Campus Kitchen" },
  { id: "rest_budget_tiffin", name: "Budget Tiffin House" },
  { id: "rest_campus_spice", name: "Campus Spice Kitchen" },
  { id: "rest_protein_factory", name: "Protein Factory" },
  { id: "rest_wok_hub", name: "Campus Wok Hub" },
  { id: "rest_madras_tiffin", name: "Madras Tiffin & Filter Coffee" },
  { id: "rest_roll_nation", name: "Roll Nation Campus" },
  { id: "rest_fitshake", name: "FitShake & Smoothie Bar" },
];

export const GroupOrderView: React.FC<GroupOrderViewProps> = ({
  user,
  groupOrders,
  activeOrderId,
  onSelectOrder,
  directory,
  catalogRecs,
  onRefreshOrder,
  onConfirmedCelebration,
  notify,
}) => {
  const [newRestaurant, setNewRestaurant] = useState("rest_greenbowl");
  const [deliveryAddress, setDeliveryAddress] = useState("North Hostel Gate, IIT North Campus");
  const [joinCodeInput, setJoinCodeInput] = useState("");
  const [inviteUserId, setInviteUserId] = useState("");
  const [itemQuantity, setItemQuantity] = useState("1");
  const [selectedItemId, setSelectedItemId] = useState("item_paneer_rice");
  const [offerCode, setOfferCode] = useState("CAMPUSGROUP10");
  const [busy, setBusy] = useState(false);

  const orderIdOf = (o: GroupOrder) => o.group_id || o.order_id || "";
  const restNameOf = (o: GroupOrder) => o.restaurant || o.restaurant_name || "Restaurant";

  const activeOrder = useMemo(
    () => groupOrders.find((o) => orderIdOf(o) === activeOrderId) || groupOrders[0] || null,
    [groupOrders, activeOrderId]
  );

  const availableDirectory = useMemo(
    () => directory.filter((d) => (d.user_id || d.id) !== user.id),
    [directory, user.id]
  );

  const addableDishes = useMemo(() => {
    const restId = activeOrder?.restaurant_id || "rest_greenbowl";
    const matching = catalogRecs.filter((r) => r.restaurant_id === restId);
    if (matching.length > 0) return matching;
    return [
      { item_id: "item_paneer_rice", name: "High-Protein Paneer Rice Bowl", price_inr: 135 } as DishRec,
      { item_id: "item_vegan_soya_pulao", name: "Soya Chunk Protein Pulao", price_inr: 120 } as DishRec,
    ];
  }, [catalogRecs, activeOrder]);

  const effectiveSelectedItem = addableDishes.some((d) => d.item_id === selectedItemId)
    ? selectedItemId
    : addableDishes[0]?.item_id || "item_paneer_rice";

  const memberRows = useMemo(() => {
    if (!activeOrder) return [];
    const breakMap = new Map((activeOrder.member_breakdown || []).map((b) => [b.user_id, b]));
    const baseList = activeOrder.members?.length ? activeOrder.members : activeOrder.member_breakdown || [];
    return baseList.map((m) => {
      const b = breakMap.get(m.user_id);
      const userItems = (activeOrder.items || []).filter((it) => it.user_id === m.user_id);
      const mealSummary =
        userItems.length > 0
          ? userItems.map((it) => `${it.item_name} ×${it.quantity}`).join(", ")
          : "Selecting dish...";
      return {
        ...m,
        payable_inr: b?.payable_inr ?? m.payable_inr ?? 0,
        payment_ready: Boolean(m.payment_ready),
        payment_settled: Boolean(m.payment_settled ?? b?.payment_settled),
        role: m.role || "member",
        mealSummary,
      };
    });
  }, [activeOrder]);
  const myMemberRow = memberRows.find((m) => m.user_id === user.id);

  const handleCreateOrder = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const created = await api.createGroupOrder({
        restaurant_id: newRestaurant,
        delivery_address: deliveryAddress || "North Hostel Gate",
      });
      const cid = orderIdOf(created);
      onSelectOrder(cid);
      await onRefreshOrder(cid);
      notify(`Created Group Order for ${restNameOf(created)}!`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Could not create group order", "err");
    } finally {
      setBusy(false);
    }
  };

  const handleJoinCode = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!joinCodeInput.trim()) return;
    setBusy(true);
    try {
      const joined = await api.joinByInviteCode(joinCodeInput.trim());
      const jid = orderIdOf(joined);
      onSelectOrder(jid);
      await onRefreshOrder(jid);
      setJoinCodeInput("");
      notify(`Joined group order via invite code ${joined.invite_code}!`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Invalid invite code", "err");
    } finally {
      setBusy(false);
    }
  };

  const handleInviteMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrder) return;
    const firstDirId = availableDirectory[0] ? (availableDirectory[0].user_id || availableDirectory[0].id || "") : "";
    const targetId = inviteUserId || firstDirId;
    if (!targetId) return;
    setBusy(true);
    try {
      await api.inviteToGroupOrder(orderIdOf(activeOrder), targetId);
      await onRefreshOrder(orderIdOf(activeOrder));
      notify("Student invited cleanly to group cart!");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Invite failed", "err");
    } finally {
      setBusy(false);
    }
  };

  const handleAddItem = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrder) return;
    setBusy(true);
    try {
      await api.addGroupItem(orderIdOf(activeOrder), effectiveSelectedItem, Math.max(1, Number(itemQuantity) || 1));
      await onRefreshOrder(orderIdOf(activeOrder));
      notify("Item added and fair split recomputed!");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to add item", "err");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleReady = async () => {
    if (!activeOrder) return;
    setBusy(true);
    try {
      const nextReady = !(myMemberRow?.payment_ready ?? false);
      await api.toggleReady(orderIdOf(activeOrder), nextReady);
      await onRefreshOrder(orderIdOf(activeOrder));
      notify(nextReady ? "Marked Ready for checkout!" : "Marked not ready.");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to update ready state", "err");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleSettle = async () => {
    if (!activeOrder) return;
    setBusy(true);
    try {
      const nextSettled = !(myMemberRow?.payment_settled ?? false);
      await api.toggleSettle(orderIdOf(activeOrder), nextSettled);
      await onRefreshOrder(orderIdOf(activeOrder));
      notify(nextSettled ? "Marked your split settled!" : "Split marked pending.");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to update settle state", "err");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmOrder = async () => {
    if (!activeOrder) return;
    setBusy(true);
    try {
      const oid = orderIdOf(activeOrder);
      const res = await api.confirmGroupOrder(oid, {
        explicit_confirmation: true,
        offer_code: offerCode || undefined,
        idempotency_key: `go-${oid}-${Date.now()}`,
      });
      onConfirmedCelebration(res);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Confirmation blocked until all participants mark Ready", "err");
    } finally {
      setBusy(false);
    }
  };

  const inviteUrl = activeOrder?.invite_code ? `${window.location.origin}/?join=${activeOrder.invite_code}` : "";
  const whatsappUrl = activeOrder?.invite_code
    ? `https://wa.me/?text=${encodeURIComponent(
        `Join my Swiggy NutriCircle group order at ${restNameOf(activeOrder)}! Use invite code ${activeOrder.invite_code} (${inviteUrl})`
      )}`
    : "";

  return (
    <div className="flex flex-col gap-gutter-xl">
      {/* Start / Join Group Order Row */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg">
        <form
          id="new-go-form"
          onSubmit={handleCreateOrder}
          className="lg:col-span-7 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md"
        >
          <div className="flex items-center gap-2">
            <ShoppingBag className="w-4 h-4 text-primary" />
            <h2 className="font-headline text-title-lg text-on-surface">Start New Group Order</h2>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
            <div>
              <label className="block font-label text-label-sm text-on-surface-variant mb-1">Campus Restaurant</label>
              <select
                name="restaurant_id"
                value={newRestaurant}
                onChange={(e) => setNewRestaurant(e.target.value)}
                className="w-full px-3 py-2 rounded-md border border-outline-variant bg-surface-container-low font-body text-body-md"
              >
                {RESTAURANTS.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-label text-label-sm text-on-surface-variant mb-1">
                Hostel / Quad Gate Address
              </label>
              <input
                name="delivery_address"
                type="text"
                value={deliveryAddress}
                onChange={(e) => setDeliveryAddress(e.target.value)}
                className="w-full px-3 py-2 rounded-md border border-outline-variant bg-surface-container-low font-body text-body-md"
              />
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-label text-label-sm text-on-surface-variant">Hostel Drop Presets:</span>
            {[
              "North Hostel Gate",
              "Boys Hostel Block A",
              "Girls Hostel Atrium",
              "Central Library Porch",
              "SAC Cafeteria Steps",
            ].map((spot) => (
              <button
                key={spot}
                type="button"
                onClick={() => setDeliveryAddress(`${spot}, ${user.campus}`)}
                className="px-2.5 py-1 rounded-full bg-surface-container-low border border-outline-variant font-label text-label-sm text-on-surface-variant hover:border-primary hover:text-primary transition-colors duration-state-change"
              >
                {spot}
              </button>
            ))}
          </div>
          <button
            type="submit"
            disabled={busy}
            className="self-start px-gutter-lg py-2.5 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container transition-colors duration-state-change"
          >
            Create Group Cart
          </button>
        </form>

        <form
          onSubmit={handleJoinCode}
          className="lg:col-span-5 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md"
        >
          <div>
            <h3 className="font-headline text-title-lg text-on-surface flex items-center gap-1.5">
              <Share2 className="w-4 h-4 text-secondary" />
              <span>Join via Invite Code</span>
            </h3>
            <p className="font-body text-body-sm text-on-surface-variant mt-1">
              Got a WhatsApp share link or 8-char code from your wingmates? Join cleanly.
            </p>
          </div>
          <div className="flex gap-gutter-sm">
            <input
              type="text"
              value={joinCodeInput}
              onChange={(e) => setJoinCodeInput(e.target.value.toUpperCase())}
              placeholder="e.g. A1B2C3D4"
              className="flex-1 px-gutter-md py-2 rounded-full border border-outline-variant bg-surface-container-low font-mono text-mono-md uppercase"
            />
            <button
              type="submit"
              disabled={busy}
              className="px-gutter-md py-2 rounded-full bg-secondary text-on-secondary font-label text-label-md hover:opacity-90"
            >
              Join Cart
            </button>
          </div>
        </form>
      </section>

      {/* Active Order Switcher Tabs */}
      {groupOrders.length > 1 && (
        <div className="flex flex-wrap gap-gutter-sm">
          {groupOrders.map((o) => {
            const oid = orderIdOf(o);
            const active = activeOrder && orderIdOf(activeOrder) === oid;
            return (
              <button
                key={oid}
                type="button"
                onClick={() => onSelectOrder(oid)}
                className={`px-gutter-md py-2 rounded-full font-label text-label-sm border transition-colors duration-state-change ${
                  active
                    ? "bg-primary text-on-primary border-primary"
                    : "bg-surface-container-lowest border-outline-variant text-on-surface hover:bg-surface-container-low"
                }`}
              >
                {restNameOf(o)} ({o.status.toUpperCase()})
              </button>
            );
          })}
        </div>
      )}

      {/* Stitch Main Workspace: Left 8-col Breakdown + Right 4-col Group Cart */}
      {activeOrder && (
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-xl items-start">
          {/* Left 8 cols */}
          <div className="lg:col-span-8 flex flex-col gap-gutter-lg">
            {/* Participants Header Banner */}
            <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-wrap items-center justify-between gap-gutter-md">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="font-headline text-title-lg text-on-surface">
                    Participants ({memberRows.length} Students)
                  </h2>
                  <span className="px-2 py-0.5 rounded bg-primary-soft text-on-primary-soft font-label text-label-sm uppercase">
                    {activeOrder.status}
                  </span>
                </div>
                <p className="font-body text-body-sm text-on-surface-variant mt-0.5">
                  {restNameOf(activeOrder)} • {activeOrder.delivery_address}
                </p>
              </div>

              {activeOrder.invite_code && (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="px-3 py-1.5 rounded-full bg-surface-container-low border border-outline-variant font-mono text-mono-sm">
                    {activeOrder.invite_code}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      navigator.clipboard?.writeText(inviteUrl);
                      notify(`Copied link (${activeOrder.invite_code})!`);
                    }}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full bg-surface-container-lowest border border-outline-variant font-label text-label-sm hover:bg-surface-container-low"
                  >
                    <Copy className="w-3.5 h-3.5" />
                    <span>Copy</span>
                  </button>
                  <a
                    href={whatsappUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded-full bg-secondary text-on-secondary font-label text-label-sm hover:opacity-90"
                  >
                    <span>Share Invite</span>
                    <ExternalLink className="w-3.5 h-3.5" />
                  </a>
                </div>
              )}
            </div>

            {/* Draft Invite & Add Item Controls */}
            {activeOrder.status === "draft" && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-md">
                <form
                  id="invite-member-form"
                  onSubmit={handleInviteMember}
                  className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-md flex flex-col gap-gutter-sm"
                >
                  <div className="font-label text-label-md text-on-surface flex items-center gap-1.5">
                    <UserPlus className="w-4 h-4 text-primary" />
                    <span>Invite Campus Peer</span>
                  </div>
                  <div className="flex gap-2">
                    <select
                      name="user_id"
                      value={
                        inviteUserId ||
                        (availableDirectory[0] ? availableDirectory[0].user_id || availableDirectory[0].id || "" : "")
                      }
                      onChange={(e) => setInviteUserId(e.target.value)}
                      className="flex-1 min-w-0 px-3 py-2 rounded-full border border-outline-variant bg-surface-container-low font-body text-body-sm"
                    >
                      {availableDirectory.map((d) => {
                        const uid = d.user_id || d.id || "";
                        return (
                          <option key={uid} value={uid}>
                            {d.full_name} ({d.campus})
                          </option>
                        );
                      })}
                    </select>
                    <button
                      type="submit"
                      disabled={busy}
                      className="px-4 py-2 rounded-full bg-primary text-on-primary font-label text-label-sm hover:bg-primary-container shrink-0"
                    >
                      Invite
                    </button>
                  </div>
                </form>

                <form
                  id="add-go-item-form"
                  onSubmit={handleAddItem}
                  className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-md flex flex-col gap-gutter-sm"
                >
                  <div className="font-label text-label-md text-on-surface flex items-center gap-1.5">
                    <Plus className="w-4 h-4 text-secondary" />
                    <span>Add Safe Dish to Cart</span>
                  </div>
                  <div className="flex gap-2">
                    <select
                      name="item_id"
                      value={effectiveSelectedItem}
                      onChange={(e) => setSelectedItemId(e.target.value)}
                      className="flex-1 min-w-0 px-3 py-2 rounded-full border border-outline-variant bg-surface-container-low font-body text-body-sm"
                    >
                      {addableDishes.map((d) => (
                        <option key={d.item_id} value={d.item_id}>
                          {d.name} (₹{d.price_inr})
                        </option>
                      ))}
                    </select>
                    <input
                      name="quantity"
                      type="number"
                      min="1"
                      max="20"
                      value={itemQuantity}
                      onChange={(e) => setItemQuantity(e.target.value)}
                      className="w-16 px-2.5 py-2 rounded-full border border-outline-variant bg-surface-container-low font-mono text-mono-sm text-center tabular-nums"
                    />
                    <button
                      type="submit"
                      disabled={busy}
                      className="px-4 py-2 rounded-full bg-secondary text-on-secondary font-label text-label-sm hover:opacity-90 shrink-0"
                    >
                      Add
                    </button>
                  </div>
                </form>
              </div>
            )}

            {/* Stitch Individual Cost Breakdown Table */}
            <div className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
              <h3 className="font-headline text-title-lg text-on-surface">Individual Cost Breakdown</h3>
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-outline-variant">
                      <th className="py-3 font-label text-label-md text-on-surface-variant">Member</th>
                      <th className="py-3 font-label text-label-md text-on-surface-variant">Selected Meal</th>
                      <th className="py-3 font-label text-label-md text-on-surface-variant">Status</th>
                      <th className="py-3 font-label text-label-md text-on-surface-variant">Payable</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-outline-variant">
                    {memberRows.map((m) => (
                      <tr key={m.user_id}>
                        <td className="py-3 pr-3">
                          <div className="font-title text-title-md text-on-surface">
                            {m.full_name} {m.user_id === user.id ? "(You)" : ""}
                          </div>
                          <div className="font-body text-body-sm text-on-surface-variant capitalize">{m.role}</div>
                        </td>
                        <td className="py-3 pr-3 font-body text-body-md text-on-surface-variant">{m.mealSummary}</td>
                        <td className="py-3 pr-3">
                          <div className="flex flex-wrap gap-1">
                            <span
                              className={`px-2 py-0.5 rounded-full font-label text-label-sm ${
                                m.payment_ready
                                  ? "bg-primary-soft text-primary"
                                  : "bg-surface-container-high text-on-surface-variant"
                              }`}
                            >
                              {m.payment_ready ? "READY" : "WAITING"}
                            </span>
                            <span
                              className={`px-2 py-0.5 rounded-full font-label text-label-sm ${
                                m.payment_settled
                                  ? "bg-primary text-on-primary"
                                  : "bg-surface-container text-on-surface-variant"
                              }`}
                            >
                              {m.payment_settled ? "SETTLED" : "UNSETTLED"}
                            </span>
                          </div>
                        </td>
                        <td className="py-3 font-mono text-mono-md text-primary tabular-nums">
                          Payable ₹{m.payable_inr.toFixed(2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* Right 4 cols: Stitch Group Cart Summary & Explicit Confirm */}
          <aside className="lg:col-span-4 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-headline text-title-lg text-on-surface">Group Cart</h2>
              <span
                className={`px-2.5 py-0.5 rounded font-label text-label-sm ${
                  activeOrder.is_live_swiggy_order
                    ? "bg-primary text-on-primary"
                    : "bg-primary-soft text-on-primary-soft"
                }`}
              >
                Swiggy MCP: {activeOrder.is_live_swiggy_order ? "LIVE" : "SANDBOX"}
              </span>
            </div>

            <div className="flex flex-col gap-gutter-sm py-gutter-sm border-y border-outline-variant">
              <div className="flex items-center justify-between">
                <span className="font-body text-body-md text-on-surface-variant">
                  Individual Total ({activeOrder.items.length} items)
                </span>
                <span className="font-mono text-mono-md text-on-surface tabular-nums">
                  ₹{activeOrder.subtotal.toFixed(2)}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="font-body text-body-md text-primary">
                  Group Offer ({activeOrder.applied_offer_code || activeOrder.offer_code || "CAMPUSGROUP10"})
                </span>
                <span className="font-mono text-mono-md text-primary tabular-nums">
                  -₹{activeOrder.discount.toFixed(2)}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="font-body text-body-md text-on-surface-variant">Delivery &amp; Packing Fees</span>
                <span className="font-mono text-mono-md text-on-surface tabular-nums">
                  ₹{activeOrder.fees.toFixed(2)}
                </span>
              </div>
            </div>

            <div className="flex items-center justify-between">
              <span className="font-headline text-title-lg text-on-surface">Estimated Group Total</span>
              <span className="font-mono text-headline-md text-primary tabular-nums">
                ₹{activeOrder.final_total.toFixed(2)}
              </span>
            </div>

            <p className="font-body text-body-sm text-on-surface-variant">
              Student Fair Split: Each roommate pays their exact item share with delivery fees split and 10% group discount applied on Swiggy Food MCP.
            </p>

            {activeOrder.status === "draft" ? (
              <div className="flex flex-col gap-gutter-sm">
                <div className="flex gap-2">
                  <button
                    id="toggle-ready-btn"
                    type="button"
                    disabled={busy}
                    onClick={handleToggleReady}
                    className="flex-1 py-2.5 px-3 rounded-full border border-primary text-primary font-label text-label-md hover:bg-primary-soft transition-colors duration-state-change"
                  >
                    {myMemberRow?.payment_ready ? "Mark Not Ready" : "Mark Ready"}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleToggleSettle}
                    className="flex-1 py-2.5 px-3 rounded-full border border-outline-variant bg-surface-container-low font-label text-label-md text-on-surface hover:bg-surface-container"
                  >
                    {myMemberRow?.payment_settled ? "Unsettle" : "Mark Settled"}
                  </button>
                </div>

                <input
                  type="text"
                  value={offerCode}
                  onChange={(e) => setOfferCode(e.target.value)}
                  placeholder="Promo code e.g. CAMPUSGROUP10"
                  className="px-gutter-md py-2 rounded-full border border-outline-variant bg-surface-container-low font-mono text-mono-sm"
                />

                <button
                  id="confirm-go-btn"
                  type="button"
                  disabled={busy}
                  onClick={handleConfirmOrder}
                  className="w-full py-3.5 px-4 rounded-full bg-primary text-on-primary font-label text-label-lg hover:bg-primary-container transition-colors duration-state-change flex items-center justify-center gap-2"
                >
                  <CheckCircle2 className="w-4 h-4" />
                  <span>Confirm ₹{activeOrder.final_total.toFixed(0)} Order</span>
                </button>
              </div>
            ) : (
              <div className="p-gutter-md rounded-md bg-primary-soft border border-primary text-on-primary-soft font-label text-label-md">
                Confirmed! Reference ID:{" "}
                {activeOrder.external_order_ref || activeOrder.swiggy_reference_id || orderIdOf(activeOrder)}
              </div>
            )}
          </aside>
        </section>
      )}
    </div>
  );
};
