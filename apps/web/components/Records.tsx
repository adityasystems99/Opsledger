import { rupees, type Dashboard } from "@/lib/api";

import { Badge, Panel, secondary } from "./ui";

function Table({ head, children }: { head: string[]; children: React.ReactNode }) {
  return (
    <div className="max-h-80 overflow-auto">
      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b">
            {head.map((name) => (
              <th key={name} className="py-1 pr-3 font-medium">
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="[&_td]:py-1 [&_td]:pr-3 [&_tr]:border-b [&_tr]:border-line">
          {children}
        </tbody>
      </table>
    </div>
  );
}

export function Records({ data, onTrace }: { data: Dashboard; onTrace: (id: string) => void }) {
  const problems = Object.entries(data.integrity ?? {}).filter(([, broken]) => broken.length > 0);
  return (
    <div className="space-y-4">
      <Panel title="Refunds">
        <Table head={["Refund", "Order", "Amount", "Status", "Transaction / reconciliation", "Attempts"]}>
          {data.refunds.map((refund) => (
            <tr key={refund.quote_id}>
              <td className="whitespace-nowrap">{refund.number}</td>
              <td className="whitespace-nowrap">{refund.order_number}</td>
              <td>{rupees(refund.amount)}</td>
              <td>
                <Badge value={refund.status} />
              </td>
              <td>
                {refund.transaction_state && <Badge value={refund.transaction_state} />}
                {refund.reconciliation && (
                  <span className="block text-xs text-ink/55">
                    {refund.reconciliation.replaceAll("_", " ").toLowerCase()}
                  </span>
                )}
              </td>
              <td>{refund.attempts}</td>
            </tr>
          ))}
        </Table>
      </Panel>

      <Panel title="Cases">
        <Table head={["Case", "State", "Priority", "Escalation", ""]}>
          {data.cases.map((item) => (
            <tr key={item.case_id}>
              <td>{item.number}</td>
              <td>
                <Badge value={item.state} />
              </td>
              <td>{item.priority}</td>
              <td>{item.escalation_reason}</td>
              <td>
                <button className={secondary} onClick={() => onTrace(item.case_id)}>
                  Trace
                </button>
              </td>
            </tr>
          ))}
        </Table>
      </Panel>

      <Panel title="Orders">
        <Table head={["Order", "Customer", "Items", "Total", "Status"]}>
          {data.orders.map((order) => (
            <tr key={order.order_number}>
              <td>
                {order.order_number} {order.chaos && <Badge value="CHAOS" />}
              </td>
              <td>
                {order.customer} ({order.tier})
              </td>
              <td>{order.items.join(", ")}</td>
              <td>{rupees(order.total)}</td>
              <td>
                <Badge value={order.status} />
              </td>
            </tr>
          ))}
        </Table>
      </Panel>

      {data.role === "REVIEWER" && (
        <>
          <Panel title="Integrity checks and audit trail">
            <p className="mb-2 text-sm">
              {problems.length === 0 ? (
                <>
                  <Badge value="OK" /> {Object.keys(data.integrity ?? {}).length} checks pass,
                  including the audit hash chain.
                </>
              ) : (
                <>
                  <Badge value="FAILED" /> {problems.map(([name]) => name).join(", ")}
                </>
              )}
            </p>
            <Table head={["#", "Event", "Actor", "Entity", "Hash"]}>
              {data.audit?.map((event) => (
                <tr key={event.sequence}>
                  <td>{event.sequence}</td>
                  <td>{event.type}</td>
                  <td>{event.actor}</td>
                  <td>{event.entity}</td>
                  <td>
                    <code>{event.hash}</code>
                  </td>
                </tr>
              ))}
            </Table>
          </Panel>
          <Panel title="Security events">
            <Table head={["Type", "Severity", "Source"]}>
              {data.security_events?.map((event, index) => (
                <tr key={index}>
                  <td>{event.type}</td>
                  <td>
                    <Badge value={event.severity} />
                  </td>
                  <td>{event.source}</td>
                </tr>
              ))}
            </Table>
          </Panel>
        </>
      )}
    </div>
  );
}
