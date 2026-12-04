import { formatMoney } from "@/lib/format";

export function MoneyDisplay({
  amountCents,
  currency = "USD",
  className = "",
  showCode = false,
}: {
  amountCents: number | null | undefined;
  currency?: string;
  className?: string;
  showCode?: boolean;
}) {
  const formatted = formatMoney(amountCents, currency);
  return (
    <span className={`font-mono tabular-nums text-[#0F172A] ${className}`}>
      {formatted}
      {showCode && amountCents !== null && amountCents !== undefined ? ` ${currency.toUpperCase()}` : ""}
    </span>
  );
}
