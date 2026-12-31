import { rupees, type Quote } from "@/lib/api";

/** The server's calculation, shown as sent. The browser adds nothing up. */
export function Breakdown({ quote }: { quote: Quote }) {
  const fees = [
    ["Shipping refunded", quote.shipping_refund, ""],
    ["Pickup fee", quote.pickup_fee, "−"],
    ["Restocking fee", quote.restocking_fee, "−"],
  ] as const;
  return (
    <div className="overflow-hidden rounded-xl border border-line bg-surface">
      <table className="w-full text-sm">
        <tbody className="tabular-nums">
          {quote.lines.map((line) => (
            <tr key={line.line_number} className="border-b border-line">
              <td className="px-3 py-2">
                {line.quantity} × {line.name}
              </td>
              <td className="px-3 py-2 text-right">{rupees(line.amount)}</td>
            </tr>
          ))}
          {fees
            .filter(([, amount]) => Number(amount) !== 0)
            .map(([label, amount, sign]) => (
              <tr key={label} className="border-b border-line text-muted">
                <td className="px-3 py-2">{label}</td>
                <td className="px-3 py-2 text-right">
                  {sign}
                  {rupees(amount)}
                </td>
              </tr>
            ))}
          <tr className="bg-brand-soft font-bold">
            <td className="px-3 py-2">Total (computed by the rules engine)</td>
            <td className="px-3 py-2 text-right">{rupees(quote.amount)}</td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}
