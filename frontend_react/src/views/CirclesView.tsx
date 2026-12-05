import React, { useEffect, useRef, useState } from "react";
import { Lock, MessageSquare, Send, Sparkles, UserCheck, Users, Vote } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { CircleMatch, CircleMessage, CirclePoll } from "../types";

function decodeHtmlEntities(raw: string): string {
  return raw
    .replace(/&#x27;/gi, "'")
    .replace(/&#39;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&");
}

interface CirclesViewProps {
  circles: CircleMatch[];
  activeCircleId: string;
  onSelectCircle: (circleId: string) => void;
  onNavigateToGroup?: () => void;
  onAiUsed: (source: string) => void;
  notify: (msg: string, tone?: "ok" | "err" | "warn") => void;
}

export const CirclesView: React.FC<CirclesViewProps> = ({
  circles,
  activeCircleId,
  onSelectCircle,
  onNavigateToGroup,
  onAiUsed,
  notify,
}) => {
  const [messages, setMessages] = useState<CircleMessage[]>([]);
  const [polls, setPolls] = useState<CirclePoll[]>([]);
  const [peers, setPeers] = useState<Array<Record<string, unknown>>>([]);
  const [summary, setSummary] = useState<string>("");
  const [suggestedDrafts, setSuggestedDrafts] = useState<Array<{ question: string; options: string[] }>>([]);
  const [chatInput, setChatInput] = useState("");
  const [pollQuestion, setPollQuestion] = useState("");
  const [pollOptions, setPollOptions] = useState("");
  const [statusBanner, setStatusBanner] = useState<string>("");
  const [wsConnected, setWsConnected] = useState(false);
  const [wsGeneration, setWsGeneration] = useState(0);

  const chatBoxRef = useRef<HTMLDivElement | null>(null);
  const wsRef = useRef<WebSocket | null>(null);

  const loadRoomData = async (cid: string) => {
    try {
      const [msgRes, pollRes] = await Promise.all([api.getMessages(cid), api.listPolls(cid)]);
      setMessages(msgRes.messages || []);
      setPolls(pollRes.polls || []);
    } catch {
      // Circle may not be joined yet
    }
  };

  useEffect(() => {
    api
      .getPeers()
      .then((res) => setPeers(res.recommended_peers || []))
      .catch(() => null);
  }, []);

  useEffect(() => {
    if (!activeCircleId) {
      setMessages([]);
      setPolls([]);
      setWsConnected(false);
      return;
    }
    loadRoomData(activeCircleId);

    const ws = api.connectCircleWs(activeCircleId, (frame) => {
      if (frame.type === "chat_message") {
        const incoming = (frame.data || frame.message) as unknown as CircleMessage | undefined;
        if (incoming && incoming.id) {
          setMessages((prev) => (prev.some((m) => m.id === incoming.id) ? prev : [...prev, incoming]));
        }
      } else if (
        frame.type === "poll_created" ||
        frame.type === "poll_updated" ||
        frame.type === "poll_vote" ||
        frame.type === "poll_closed"
      ) {
        api.listPolls(activeCircleId).then((r) => setPolls(r.polls || [])).catch(() => null);
      }
    });
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    wsRef.current = ws;

    return () => {
      ws.close();
      wsRef.current = null;
    };
  }, [activeCircleId, wsGeneration]);

  useEffect(() => {
    if (chatBoxRef.current) {
      chatBoxRef.current.scrollTop = chatBoxRef.current.scrollHeight;
    }
  }, [messages.length]);

  const handleJoin = async (cid: string) => {
    try {
      await api.joinCircle(cid);
      onSelectCircle(cid);
      setWsGeneration((g) => g + 1);
      notify(`Joined ${cid} cleanly!`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Could not join circle", "err");
    }
  };

  const handleSendMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chatInput.trim() || !activeCircleId) return;
    try {
      await api.postMessage(activeCircleId, chatInput);
      setChatInput("");
      await loadRoomData(activeCircleId);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to send message", "err");
    }
  };

  const handleCreatePoll = async (e: React.FormEvent) => {
    e.preventDefault();
    const opts = pollOptions
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (!pollQuestion.trim() || opts.length < 2) {
      notify("Enter a question and at least 2 comma-separated options.", "warn");
      return;
    }
    try {
      await api.createPoll(activeCircleId, { question: pollQuestion.trim(), options: opts, allow_vote_change: false });
      setPollQuestion("");
      setPollOptions("");
      await loadRoomData(activeCircleId);
      notify("Poll published to circle!");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Poll creation failed", "err");
    }
  };

  const handleVote = async (pollId: string, optionId: string) => {
    try {
      await api.votePoll(pollId, optionId);
      setStatusBanner("Vote Recorded!");
      await loadRoomData(activeCircleId);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setStatusBanner(`Vote rejected: ${err.message}`);
      } else {
        setStatusBanner(`Vote rejected: ${err instanceof Error ? err.message : "Error"}`);
      }
    }
  };

  const handleSummarize = async () => {
    if (!activeCircleId) return;
    try {
      const res = await api.getCircleSummary(activeCircleId);
      setSummary(res.summary);
      if (res.ai_source) onAiUsed(res.ai_source);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Summary unavailable", "err");
    }
  };

  const handleSuggestPolls = async () => {
    if (!activeCircleId) return;
    try {
      const res = await api.suggestPolls(activeCircleId, "lunch", 150);
      setSuggestedDrafts(res.suggested_polls || []);
      if (res.ai_source) onAiUsed(res.ai_source);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Poll suggestions unavailable", "err");
    }
  };

  const activeCircle = circles.find((c) => c.circle_id === activeCircleId);

  return (
    <div className="flex flex-col gap-gutter-xl">
      {/* Stitch Recommended Circles */}
      <section className="flex flex-col gap-gutter-md">
        <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
          <h2 className="font-headline text-headline-md text-on-surface">Recommended Circles for You</h2>
          <div className="flex flex-wrap items-center gap-gutter-sm">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-primary-soft text-on-primary-soft font-label text-label-sm">
              <Lock className="w-3.5 h-3.5 text-primary" />
              <span>Privacy Notice: Allergies are never shared publicly</span>
            </span>
            <span className="px-2.5 py-1 rounded-full bg-surface-container-lowest border border-outline-variant font-mono text-mono-sm text-primary">
              WebSocket: {wsConnected ? "LIVE" : "READY"}
            </span>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-gutter-lg items-stretch">
          {circles.map((c) => {
            const isCurrent = activeCircleId === c.circle_id;
            const joined = Boolean((c as CircleMatch & { is_joined?: boolean }).is_joined);
            return (
              <article
                key={c.circle_id}
                className={`h-full rounded-lg bg-surface-container-lowest border p-gutter-lg flex flex-col justify-between gap-gutter-md ${
                  isCurrent ? "border-primary ring-2 ring-primary/20" : "border-outline-variant"
                }`}
              >
                <div className="flex flex-col gap-gutter-sm">
                  <div className="flex items-center justify-between gap-2">
                    <span className="px-2.5 py-1 rounded-full bg-primary-soft text-on-primary-soft font-mono text-mono-sm tabular-nums whitespace-nowrap shrink-0">
                      {Math.round(c.match_score * 100)}% Match
                    </span>
                    <span className="font-body text-body-sm text-on-surface-variant truncate">
                      {c.campus || "Campus"} • {c.diet_scope}
                      {c.is_cross_college ? " • Cross-College" : ""}
                    </span>
                  </div>
                  <h3 className="font-headline text-title-lg text-on-surface">{c.name}</h3>
                  <p className="font-body text-body-md text-on-surface-variant line-clamp-2">{c.description}</p>
                </div>

                <button
                  type="button"
                  data-join-circle={c.circle_id}
                  onClick={() => handleJoin(c.circle_id)}
                  className={`w-full py-2.5 px-gutter-md rounded-full font-label text-label-md transition-colors duration-state-change ${
                    isCurrent
                      ? "bg-primary-soft text-on-primary-soft border border-primary"
                      : joined
                      ? "bg-surface-container-low text-on-surface border border-outline-variant hover:bg-surface-container"
                      : "bg-primary text-on-primary hover:bg-primary-container"
                  }`}
                >
                  {isCurrent ? "Active Room" : joined ? `Open ${c.name}` : `Join ${c.name}`}
                </button>
              </article>
            );
          })}
        </div>
      </section>

      {/* Public KMeans Food Persona Peers Strip */}
      {peers.length > 0 && (
        <section className="rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <UserCheck className="w-4 h-4 text-primary" />
              <h2 className="font-headline text-title-lg text-on-surface">
                Public Food Persona Peers (Opt-In Taste Similarity)
              </h2>
            </div>
            <span className="font-body text-body-sm text-on-surface-variant">
              Clustered by budget &amp; cuisines only — zero health fields exposed
            </span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-gutter-md">
            {peers.slice(0, 3).map((peer, idx) => (
              <div
                key={String(peer.user_id || idx)}
                className="rounded-md bg-surface-container-low border border-outline-variant p-3.5 flex items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <p className="font-title text-title-md text-on-surface truncate">
                    {String(peer.full_name || "Campus Peer")}
                  </p>
                  <p className="font-body text-body-sm text-on-surface-variant truncate">
                    {String(peer.food_persona || peer.persona_label || "Campus Foodie")} •{" "}
                    {String(peer.campus || "Campus")}
                  </p>
                </div>
                <span className="px-2.5 py-0.5 rounded-full bg-primary-soft text-primary font-mono text-mono-sm tabular-nums shrink-0">
                  {Math.round(Number(peer.similarity_score ?? peer.match_score ?? 0.85) * 100)}%
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Stitch Social Poll & Community Chat Workspace */}
      {activeCircleId && (
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
          {/* Left 6 cols: Live Polls + Create Poll */}
          <div className="lg:col-span-6 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
            <div className="flex flex-col gap-gutter-md">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="font-headline text-title-lg text-on-surface flex items-center gap-1.5">
                    <Vote className="w-4 h-4 text-secondary" />
                    <span>{activeCircle?.name || activeCircleId} • Meal Polls</span>
                  </h2>
                  <p className="font-body text-body-sm text-on-surface-variant">
                    Vote to pick today&apos;s circle restaurant &amp; launch group order
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleSuggestPolls}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full bg-secondary-soft text-on-secondary-soft font-label text-label-sm hover:opacity-90"
                >
                  <Sparkles className="w-3.5 h-3.5 text-secondary" />
                  <span>Suggest Polls with AI</span>
                </button>
              </div>

              {statusBanner && (
                <div className="p-2.5 rounded-md bg-primary-soft border border-primary/30 font-label text-label-sm text-on-primary-soft">
                  {statusBanner}
                </div>
              )}

              {suggestedDrafts.length > 0 && (
                <div className="p-3 rounded-md bg-secondary-soft border border-secondary/30 flex flex-col gap-2">
                  <div className="font-label text-label-sm text-on-secondary-soft">
                    AI Poll Drafts (Review Before Publishing)
                  </div>
                  {suggestedDrafts.map((d, idx) => (
                    <div
                      key={idx}
                      className="flex items-center justify-between gap-2 bg-surface-container-lowest p-2.5 rounded-md border border-outline-variant"
                    >
                      <div className="min-w-0">
                        <div className="font-title text-label-md text-on-surface truncate">{d.question}</div>
                        <div className="font-body text-body-sm text-on-surface-variant truncate">
                          {d.options.join(" • ")}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setPollQuestion(d.question);
                          setPollOptions(d.options.join(", "));
                        }}
                        className="px-3 py-1 rounded-full bg-primary text-on-primary font-label text-label-sm shrink-0"
                      >
                        Use Draft
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <div className="flex flex-col gap-gutter-md max-h-80 overflow-y-auto pr-1">
                {polls.map((poll) => {
                  const pid = poll.poll_id || poll.id || "";
                  const totalVotes = Math.max(
                    poll.total_votes ?? 0,
                    poll.options.reduce((sum, opt) => sum + (poll.vote_counts?.[opt.id] ?? opt.votes ?? 0), 0)
                  );
                  const maxCnt = Math.max(
                    1,
                    ...poll.options.map((opt) => poll.vote_counts?.[opt.id] ?? opt.votes ?? 0)
                  );
                  return (
                    <div key={pid} className="flex flex-col gap-gutter-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-title text-title-md text-on-surface">{poll.question}</span>
                        <span className="px-2 py-0.5 rounded bg-secondary-soft text-on-secondary-soft font-mono text-mono-sm tabular-nums shrink-0">
                          {totalVotes} votes
                        </span>
                      </div>

                      <div className="flex flex-col gap-gutter-xs">
                        {poll.options.map((opt) => {
                          const cnt = poll.vote_counts?.[opt.id] ?? opt.votes ?? 0;
                          const pct = totalVotes > 0 ? Math.round((cnt / totalVotes) * 100) : 0;
                          const isLeader = cnt > 0 && cnt === maxCnt;
                          return (
                            <button
                              key={opt.id}
                              type="button"
                              data-vote-poll={`${pid}:${opt.id}`}
                              onClick={() => handleVote(pid, opt.id)}
                              className={`text-left rounded-md p-3 flex flex-col gap-1.5 border transition-colors duration-state-change ${
                                isLeader
                                  ? "bg-primary-soft border-primary"
                                  : "bg-surface-container-low border-outline-variant hover:border-primary"
                              }`}
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-title text-title-md text-on-surface">{opt.label}</span>
                                <span
                                  className={`font-mono text-mono-sm tabular-nums ${
                                    isLeader ? "text-primary" : "text-on-surface-variant"
                                  }`}
                                >
                                  {cnt} votes ({pct}%)
                                </span>
                              </div>
                              <div className="w-full h-2 rounded-full bg-surface-container-lowest overflow-hidden">
                                <div
                                  className={`h-full rounded-full ${isLeader ? "bg-primary" : "bg-secondary"}`}
                                  style={{ width: `${Math.max(4, pct)}%` }}
                                />
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="flex flex-col gap-gutter-md pt-gutter-sm border-t border-outline-variant">
              <form id="create-poll-form" onSubmit={handleCreatePoll} className="flex flex-col gap-gutter-xs">
                <div className="font-label text-label-md text-on-surface flex items-center gap-1.5">
                  <Users className="w-3.5 h-3.5 text-primary" />
                  <span>Create Manual Poll</span>
                </div>
                <input
                  name="question"
                  type="text"
                  value={pollQuestion}
                  onChange={(e) => setPollQuestion(e.target.value)}
                  placeholder="Poll question..."
                  className="w-full rounded-full px-gutter-md py-2 border border-outline-variant bg-surface-container-low font-body text-body-sm"
                />
                <div className="flex gap-2">
                  <input
                    name="options"
                    type="text"
                    value={pollOptions}
                    onChange={(e) => setPollOptions(e.target.value)}
                    placeholder="Option A, Option B, Option C"
                    className="flex-1 rounded-full px-gutter-md py-2 border border-outline-variant bg-surface-container-low font-body text-body-sm"
                  />
                  <button
                    type="submit"
                    className="px-gutter-md py-2 rounded-full bg-primary text-on-primary font-label text-label-sm hover:bg-primary-container transition-colors duration-state-change"
                  >
                    Publish
                  </button>
                </div>
              </form>

              {onNavigateToGroup && (
                <button
                  type="button"
                  onClick={onNavigateToGroup}
                  className="w-full py-2.5 rounded-full bg-primary text-on-primary text-center font-label text-label-md hover:bg-primary-container transition-colors duration-state-change"
                >
                  Start Group Order from Winner
                </button>
              )}
            </div>
          </div>

          {/* Right 6 cols: Stitch Circle Activity & Chat */}
          <div className="lg:col-span-6 rounded-lg bg-surface-container-lowest border border-outline-variant p-gutter-lg flex flex-col justify-between gap-gutter-md">
            <div className="flex flex-col gap-gutter-md">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h2 className="font-headline text-title-lg text-on-surface flex items-center gap-1.5">
                    <MessageSquare className="w-4 h-4 text-primary" />
                    <span>Circle Activity &amp; Chat</span>
                  </h2>
                  <p className="font-body text-body-sm text-on-surface-variant">Moderated by Social AI</p>
                </div>
                <button
                  type="button"
                  onClick={handleSummarize}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full bg-primary-soft text-on-primary-soft font-label text-label-sm hover:opacity-90"
                >
                  <Sparkles className="w-3.5 h-3.5 text-primary" />
                  <span>AI Summary</span>
                </button>
              </div>

              {summary && (
                <div className="p-3 rounded-md bg-primary-soft border border-primary text-body-sm text-on-primary-soft">
                  {summary}
                </div>
              )}

              <div
                id="circle-chat-box"
                ref={chatBoxRef}
                className="h-72 overflow-y-auto flex flex-col gap-gutter-sm pr-1"
              >
                {messages.length === 0 && (
                  <div className="rounded-md bg-surface-container-low p-gutter-md font-body text-body-sm text-on-surface-variant">
                    No messages yet—start coordinating lunch with your circle!
                  </div>
                )}
                {messages.map((m) => (
                  <div
                    key={m.id}
                    className="rounded-md bg-surface-container-low border border-outline-variant/60 p-gutter-md flex flex-col gap-1"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-label text-label-md text-primary">{m.sender_name}</span>
                      <span className="font-body text-body-sm text-on-surface-variant">
                        {m.created_at ? new Date(m.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "now"}
                      </span>
                    </div>
                    <p className="font-body text-body-md text-on-surface">{decodeHtmlEntities(m.content)}</p>
                  </div>
                ))}
              </div>
            </div>

            <div className="flex flex-col gap-gutter-xs pt-gutter-sm border-t border-outline-variant">
              <div className="flex flex-wrap gap-1.5">
                {[
                  "Ordering lunch to Hostel Gate—who's in?",
                  "Mess skipped today, let's split 10% off!",
                  "Up for 11PM coffee & paneer wrap run?",
                ].map((starter) => (
                  <button
                    key={starter}
                    type="button"
                    onClick={() => setChatInput(starter)}
                    className="px-2.5 py-1 rounded-full bg-surface-container-low border border-outline-variant font-label text-label-sm text-on-surface-variant hover:border-primary hover:text-primary transition-colors duration-state-change"
                  >
                    {starter}
                  </button>
                ))}
              </div>
              <form id="chat-form" onSubmit={handleSendMessage} className="flex items-center gap-gutter-sm">
                <input
                  id="chat-input"
                  type="text"
                  value={chatInput}
                  onChange={(e) => setChatInput(e.target.value)}
                  placeholder={`Message ${activeCircle?.name || "circle"}...`}
                  className="flex-1 rounded-full bg-surface-container-low border border-outline-variant px-gutter-md py-2.5 font-body text-body-md text-on-surface"
                />
                <button
                  type="submit"
                  className="inline-flex items-center gap-1.5 px-gutter-lg py-2.5 rounded-full bg-primary text-on-primary font-label text-label-md hover:bg-primary-container transition-colors duration-state-change"
                >
                  <Send className="w-3.5 h-3.5" />
                  <span>Send</span>
                </button>
              </form>
            </div>
          </div>
        </section>
      )}
    </div>
  );
};
