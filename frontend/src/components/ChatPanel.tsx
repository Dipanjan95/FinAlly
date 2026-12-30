import { memo, useEffect, useRef, useState } from "react";
import { getChat, RequestError, sendChat } from "@/lib/api";
import { formatMoney, formatQuantity } from "@/lib/format";
import { RequestIds } from "@/lib/requestId";
import type { Actions, ActionStatus, ChatMessage, TradeAction, WatchlistAction } from "@/lib/types";

const suggestions = ["How is my portfolio doing?", "Buy 5 shares of AAPL", "Add PYPL to my watchlist"];

interface ChatPanelProps {
  className: string;
  /** Called after every reply, because the assistant can trade and edit the watchlist. */
  onReply: () => Promise<void>;
  onClose: () => void;
}

export const ChatPanel = memo(function ChatPanel(props: ChatPanelProps) {
  const { className, onReply, onClose } = props;
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestIds = useRef(new RequestIds());
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    getChat().then(
      // Messages sent while this was loading are newer than what it returns
      (past) => setMessages((current) => (current.length ? current : past)),
      () => setError("Past messages couldn't be loaded."),
    );
  }, []);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [messages, sending]);

  async function send(text: string) {
    const content = text.trim();
    if (!content || sending !== null) return;
    setSending(content);
    setDraft("");
    setError(null);
    try {
      const reply = await sendChat(requestIds.current.idFor(content), content);
      requestIds.current.settle();
      const { message, trades, watchlist_changes } = reply;
      const created_at = new Date().toISOString();
      setMessages((current) => [
        ...current,
        { role: "user", content, actions: null, created_at },
        { role: "assistant", content: message, actions: { trades, watchlist_changes }, created_at },
      ]);
    } catch (e) {
      const { message, answered } = e as RequestError;
      if (answered) requestIds.current.settle();
      setError(answered ? message : `${message} Send it again: nothing will be done twice.`);
      setDraft(content);
    } finally {
      setSending(null);
      await onReply();
    }
  }

  return (
    <aside id="chat" aria-label="Chat" className={`min-h-0 flex-col bg-panel ${className}`}>
      <div className="flex items-center justify-between px-3 pt-2.5 pb-1.5">
        <h2 className="font-semibold">Ask FinAlly</h2>
        {/* On narrow screens the panel covers the header's button */}
        <button
          type="button"
          aria-label="Close chat"
          onClick={onClose}
          className="px-2 text-lg leading-none text-muted hover:text-ink xl:hidden"
        >
          ×
        </button>
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-3 py-2">
        {messages.length === 0 && sending === null && (
          <div className="mt-auto flex flex-col items-start gap-2">
            <p className="text-muted">
              Ask about your holdings, or tell FinAlly what to trade. Trades happen straight away.
            </p>
            {suggestions.map((text) => (
              <button
                key={text}
                type="button"
                onClick={() => send(text)}
                className="text-left text-account hover:underline"
              >
                {text}
              </button>
            ))}
          </div>
        )}
        {messages.map((message, i) => (
          <Message key={i} {...message} />
        ))}
        {sending !== null && (
          <>
            <Message role="user" content={sending} actions={null} />
            <p role="status" className="animate-pulse text-muted motion-reduce:animate-none">
              Thinking…
            </p>
          </>
        )}
        <div ref={end} />
      </div>
      {error && (
        <p role="alert" className="px-3 pb-2 text-down">
          {error}
        </p>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void send(draft);
        }}
        className="flex gap-2 border-t border-line p-2"
      >
        <input
          aria-label="Message"
          placeholder="Message FinAlly"
          value={draft}
          readOnly={sending !== null}
          onChange={(event) => {
            requestIds.current.settle();
            setDraft(event.target.value);
          }}
          className="field min-w-0 flex-1"
        />
        <button type="submit" disabled={sending !== null || !draft.trim()} className="submit">
          Send
        </button>
      </form>
    </aside>
  );
});

function Message({ role, content, actions }: Pick<ChatMessage, "role" | "content" | "actions">) {
  if (role === "user") {
    return (
      <p className="ml-8 self-end rounded-sm bg-raised px-2.5 py-1.5 break-words whitespace-pre-wrap">
        {content}
      </p>
    );
  }
  return (
    <div className="mr-4">
      <p className="break-words whitespace-pre-wrap">{content}</p>
      {actions && <ActionList {...actions} />}
    </div>
  );
}

function describeTrade({ side, quantity, ticker, status, price, error }: TradeAction): string {
  const order = `${formatQuantity(quantity)} ${ticker}`;
  if (status === "ok") {
    return `${side === "buy" ? "Bought" : "Sold"} ${order} at ${formatMoney(price ?? 0)}`;
  }
  if (status === "error") return `Didn't ${side} ${order}. ${error}`;
  return `Not executed: ${side} ${order}`;
}

function describeWatchlistChange({ ticker, action, status, error }: WatchlistAction): string {
  if (status === "ok") {
    return action === "add"
      ? `Added ${ticker} to the watchlist`
      : `Removed ${ticker} from the watchlist`;
  }
  if (status === "error") return `Didn't ${action} ${ticker}. ${error}`;
  return `Not executed: ${action} ${ticker}`;
}

const marks: Record<ActionStatus, { mark: string; tone: string }> = {
  ok: { mark: "✓", tone: "text-up" },
  error: { mark: "✕", tone: "text-down" },
  pending: { mark: "–", tone: "text-muted" },
};

function ActionList({ trades, watchlist_changes }: Actions) {
  const items = [
    ...watchlist_changes.map((c) => ({ status: c.status, text: describeWatchlistChange(c) })),
    ...trades.map((t) => ({ status: t.status, text: describeTrade(t) })),
  ];
  if (items.length === 0) return null;
  return (
    <ul className="figures mt-2 flex flex-col gap-1 border-l-2 border-line pl-2.5">
      {items.map(({ status, text }, i) => (
        <li key={i} className="flex gap-2">
          <span aria-hidden className={marks[status].tone}>
            {marks[status].mark}
          </span>
          {text}
        </li>
      ))}
    </ul>
  );
}
