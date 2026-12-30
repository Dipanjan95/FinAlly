import { formatMoney, formatSignedMoney, toneOf } from "@/lib/format";
import type { ConnectionStatus } from "@/lib/usePriceStream";
import type { LivePortfolio } from "@/lib/valuation";

const statuses: Record<ConnectionStatus, { label: string; dot: string }> = {
  connected: { label: "Live", dot: "bg-up" },
  reconnecting: { label: "Reconnecting", dot: "bg-focus" },
  disconnected: { label: "Disconnected", dot: "bg-down" },
};

interface HeaderProps {
  portfolio: LivePortfolio | null;
  status: ConnectionStatus;
  chatOpen: boolean;
  onToggleChat: () => void;
}

export function Header({ portfolio, status, chatOpen, onToggleChat }: HeaderProps) {
  const { label, dot } = statuses[status];
  return (
    <header className="flex flex-wrap items-center gap-x-8 gap-y-2 border-b border-line bg-ground px-3 py-2">
      <h1 className="text-lg font-bold [font-stretch:115%]">FinAlly</h1>
      <dl className="flex flex-wrap items-baseline gap-x-6 gap-y-1">
        <Figure label="Total value" className="text-xl font-semibold">
          {portfolio && formatMoney(portfolio.total)}
        </Figure>
        <Figure label="Cash">{portfolio && formatMoney(portfolio.cash)}</Figure>
        <Figure label="Unrealized P&L" className={portfolio ? toneOf(portfolio.pnl) : ""}>
          {portfolio && formatSignedMoney(portfolio.pnl)}
        </Figure>
      </dl>
      <div className="ml-auto flex items-center gap-4">
        <span role="status" className="flex items-center gap-2">
          <span className={`size-2 rounded-full ${dot}`} />
          {label}
        </span>
        <button
          type="button"
          aria-expanded={chatOpen}
          aria-controls="chat"
          onClick={onToggleChat}
          className="rounded-sm border border-line px-2.5 py-1 hover:bg-raised"
        >
          {chatOpen ? "Hide chat" : "Show chat"}
        </button>
      </div>
    </header>
  );
}

function Figure({
  label,
  className = "",
  children,
}: {
  label: string;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-baseline gap-2">
      <dt className="text-muted">{label}</dt>
      <dd className={`figures ${className}`}>{children ?? "–"}</dd>
    </div>
  );
}
