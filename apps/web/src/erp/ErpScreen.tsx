import { useEffect, useState } from "react";

type Account = {
  account_code: string;
  account_name: string;
  kind: string;
  debit: number;
  credit: number;
  balance: number;
};

type Order = {
  order_code: string;
  shop_name: string;
  product_name: string;
  qty: number;
  unit: string;
  status: string;
  version: number;
  term_code: string;
  due_date: string;
  total: number;
  goods_ex_gst: number;
  discount: number;
  delivery_ex_gst: number;
  cgst: number;
  sgst: number;
};

type JournalLine = {
  journal_id: string;
  line_no: number;
  account_code: string;
  account_name: string;
  shop_name: string;
  order_code: string | null;
  debit: number;
  credit: number;
  memo: string;
};

type EventRow = {
  order_code: string;
  version: number;
  event_type: string;
  before_total: number | null;
  after_total: number;
};

type Books = {
  accounts: Account[];
  orders: Order[];
  journal: JournalLine[];
  events: EventRow[];
};

type View = "overview" | "orders" | "journal" | "accounts";

const rupee = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });

export function ErpScreen() {
  const [books, setBooks] = useState<Books | null>(null);
  const [error, setError] = useState("");
  const [view, setView] = useState<View>("overview");
  const [selected, setSelected] = useState<string | null>(null);

  useEffect(() => {
    fetch("/v1/erp")
      .then(async (response) => {
        if (!response.ok) throw new Error(await response.text());
        return response.json();
      })
      .then((body: Books) => setBooks(body))
      .catch(() => setError("The books are not available yet."));
  }, []);

  const ar = books?.accounts.find((row) => row.account_code === "AR");
  const sales = books?.accounts.find((row) => row.account_code === "SALES");
  const order = books?.orders.find((row) => row.order_code === selected) ?? null;

  return (
    <div className="erp">
      <nav>
        <p>Ledger</p>
        <button type="button" className={view === "overview" ? "active" : ""} onClick={() => setView("overview")}>Overview</button>
        <button type="button" className={view === "orders" ? "active" : ""} onClick={() => setView("orders")}>Orders</button>
        <button type="button" className={view === "journal" ? "active" : ""} onClick={() => setView("journal")}>Journal</button>
        <button type="button" className={view === "accounts" ? "active" : ""} onClick={() => setView("accounts")}>Accounts</button>
        <a href="/">Shop</a>
      </nav>
      <main className="sheet">
        <p className="phase">ERP</p>
        <h1 className="mark">Accounts, orders, and history</h1>
        {error && <p>{error}</p>}
        {books && view === "overview" && (
          <>
            <div className="figures">
              <article className="figure due">
                <span>Shops still owe</span>
                <b>{rupee.format(ar?.balance ?? 0)}</b>
              </article>
              <article className="figure">
                <span>Sales</span>
                <b>{rupee.format(sales?.balance ?? 0)}</b>
              </article>
              <article className="figure">
                <span>Open refill orders</span>
                <b>{books.orders.filter((row) => row.status === "placed").length}</b>
              </article>
            </div>
            <p>Anna Nagar starts with an unpaid invoice. A new refill adds a journal only after the price yes.</p>
          </>
        )}
        {books && view === "orders" && (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Shop</th>
                  <th>Refill</th>
                  <th>Term</th>
                  <th>Due</th>
                  <th className="num">Total</th>
                  <th>Version</th>
                </tr>
              </thead>
              <tbody>
                {books.orders.length === 0 && (
                  <tr>
                    <td colSpan={7}>No refill has been confirmed yet. Place one from the shop page.</td>
                  </tr>
                )}
                {books.orders.map((row) => (
                  <tr key={row.order_code}>
                    <td>
                      <button className="row-button" type="button" onClick={() => setSelected(row.order_code)}>
                        {row.order_code}
                      </button>
                    </td>
                    <td>{row.shop_name}</td>
                    <td>{row.qty} {row.unit} {row.product_name}</td>
                    <td>{row.term_code}</td>
                    <td>{row.due_date}</td>
                    <td className="num">{rupee.format(row.total)}</td>
                    <td>{row.version} · {row.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {order && (
              <section>
                <h2>{order.order_code}</h2>
                <p>
                  Goods {rupee.format(order.goods_ex_gst)}, discount {rupee.format(order.discount)}, delivery {rupee.format(order.delivery_ex_gst)}, CGST {rupee.format(order.cgst)}, SGST {rupee.format(order.sgst)}.
                </p>
                <h3>History</h3>
                <ul className="history">
                  {books.events.filter((event) => event.order_code === order.order_code).map((event) => (
                    <li key={`${event.order_code}-${event.version}`}>
                      Version {event.version}, {event.event_type}. {event.before_total == null ? "Opened at" : `From ${rupee.format(event.before_total)} to`} {rupee.format(event.after_total)}.
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
        )}
        {books && view === "journal" && (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Journal</th>
                  <th>Account</th>
                  <th>Shop</th>
                  <th>Order</th>
                  <th>Memo</th>
                  <th className="num">Debit</th>
                  <th className="num">Credit</th>
                </tr>
              </thead>
              <tbody>
                {books.journal.map((line) => (
                  <tr key={`${line.journal_id}-${line.line_no}`}>
                    <td>{line.journal_id}.{line.line_no}</td>
                    <td>{line.account_name}</td>
                    <td>{line.shop_name}</td>
                    <td>{line.order_code ?? "—"}</td>
                    <td>{line.memo}</td>
                    <td className="num">{line.debit ? rupee.format(line.debit) : ""}</td>
                    <td className="num">{line.credit ? rupee.format(line.credit) : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {books && view === "accounts" && (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Account</th>
                  <th>Kind</th>
                  <th className="num">Debit</th>
                  <th className="num">Credit</th>
                  <th className="num">Balance</th>
                </tr>
              </thead>
              <tbody>
                {books.accounts.map((row) => (
                  <tr key={row.account_code}>
                    <td>{row.account_code}</td>
                    <td>{row.account_name}</td>
                    <td>{row.kind}</td>
                    <td className="num">{rupee.format(row.debit)}</td>
                    <td className="num">{rupee.format(row.credit)}</td>
                    <td className="num">{rupee.format(row.balance)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </div>
  );
}
