import { rupees, type Quote } from "@/lib/api";

/** The server's calculation, shown as sent. The browser adds nothing up. */
export function Breakdown({ quote }: { quote: Quote }) {
  const fees = [
    ["Shipping refunded", quote.shipping_refund, ""],
    ["Pickup fee", quote.pickup_fee, "−"],
    ["Restocking fee", quote.restocking_fee, "−"],
  ] as const;
  return (
    <table className="w-full text-sm">
      <tbody>
        {quote.lines.map((line) => (
          <tr key={line.line_number} className="border-b border-line">
            <td className="py-1">
              {line.quantity} x {line.name}
            </td>
            <td className="text-right">{rupees(line.amount)}</td>
          </tr>
        ))}
        {fees
          .filter(([, amount]) => Number(amount) !== 0)
          .map(([label, amount, sign]) => (
            <tr key={label} className="border-b border-line">
              <td className="py-1">{label}</td>
              <td className="text-right">
                {sign}
                {rupees(amount)}
              </td>
            </tr>
          ))}
        <tr className="font-semibold">
          <td className="py-1">Total (computed by the rules engine)</td>
          <td className="text-right">{rupees(quote.amount)}</td>
        </tr>
      </tbody>
    </table>
  );
}
