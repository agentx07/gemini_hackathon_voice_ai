import { useEffect, useState, type FormEvent } from "react";
import { ChatThread, type ChatLine } from "../chat";
import { GoodsPhoto } from "../goods";

const KEY = "refill_manager";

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
  shop_code: string;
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
  warehouse_name?: string;
  accounts: Account[];
  orders: Order[];
  journal: JournalLine[];
  events: EventRow[];
};

type View = "books" | "orders" | "journal" | "accounts";

const SHOP_FILTER = [
  { code: "", label: "All shops" },
  { code: "anna-nagar", label: "Anna Nagar" },
  { code: "t-nagar", label: "T Nagar" },
  { code: "kilpauk", label: "Kilpauk" },
];

const rupee = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });

function dueLabel(iso: string) {
  const [year, month, day] = iso.split("-").map(Number);
  if (!year || !month || !day) return iso;
  return new Date(year, month - 1, day).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

function unitLabel(unit: string) {
  return unit === "l" ? "litre" : unit;
}

function statusLabel(status: string) {
  if (status === "placed") return "Accepted";
  if (status === "awaiting_payment") return "Waiting for payment";
  if (status === "closed") return "Closed";
  if (status === "cancelled") return "Cancelled";
  return status;
}

function termLabel(term: string) {
  if (term === "COD") return "Cash on delivery";
  if (term === "NET14") return "Pay in 14 days";
  return term;
}

function accountBalance(accounts: Account[], code: string) {
  return accounts.find((row) => row.account_code === code)?.balance ?? 0;
}

function round2(value: number) {
  return Math.round(value * 100) / 100;
}

function shopStats(journal: JournalLine[]) {
  const map = new Map<string, { shop: string; sales: number; owed: number; cash: number }>();
  for (const line of journal) {
    const shop = line.shop_name || "Warehouse";
    const row = map.get(shop) ?? { shop, sales: 0, owed: 0, cash: 0 };
    if (line.account_code === "SALES") row.sales = round2(row.sales + line.credit - line.debit);
    if (line.account_code === "AR") row.owed = round2(row.owed + line.debit - line.credit);
    if (line.account_code === "CASH") row.cash = round2(row.cash + line.debit - line.credit);
    map.set(shop, row);
  }
  return [...map.values()].sort((a, b) => b.sales + b.owed - (a.sales + a.owed));
}

export function ErpScreen() {
  const [token, setToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [warehouse, setWarehouse] = useState("Mandi House");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [notice, setNotice] = useState("");
  const [books, setBooks] = useState<Books | null>(null);
  const [error, setError] = useState("");
  const [view, setView] = useState<View>("books");
  const [selected, setSelected] = useState<string | null>(null);
  const [thread, setThread] = useState<ChatLine[] | null>(null);
  const [shopFilter, setShopFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [dueFrom, setDueFrom] = useState("");
  const [dueTo, setDueTo] = useState("");
  const [journalAccount, setJournalAccount] = useState("all");
  const [journalShop, setJournalShop] = useState("all");
  const [journalMemo, setJournalMemo] = useState("all");
  const [accountKind, setAccountKind] = useState("all");
  const [accountQuery, setAccountQuery] = useState("");

  useEffect(() => {
    document.title = warehouse;
  }, [warehouse]);

  useEffect(() => {
    const saved = localStorage.getItem(KEY);
    if (!saved) return;
    fetch(`/v1/erp?token=${saved}`)
      .then(async (response) => {
        if (!response.ok) return null;
        return response.json() as Promise<Books>;
      })
      .then((body) => {
        if (!body) {
          localStorage.removeItem(KEY);
          return;
        }
        setToken(saved);
        setBooks(body);
        if (body.warehouse_name) setWarehouse(body.warehouse_name);
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!token || !ready) return;
    fetch(`/v1/erp?token=${token}`)
      .then(async (response) => {
        if (response.status === 401) {
          localStorage.removeItem(KEY);
          setToken(null);
          setReady(false);
          setBooks(null);
          setNotice("Sign in again.");
          return null;
        }
        if (!response.ok) throw new Error(await response.text());
        return response.json() as Promise<Books>;
      })
      .then((body) => {
        if (!body) return;
        setBooks(body);
        if (body.warehouse_name) setWarehouse(body.warehouse_name);
        setError("");
      })
      .catch(() => setError("The books are not available yet."));
  }, [token, ready]);

  useEffect(() => {
    if (!token || !selected) {
      setThread(null);
      return;
    }
    let ignore = false;
    setThread(null);
    fetch(`/v1/erp/chat?token=${encodeURIComponent(token)}&order_code=${encodeURIComponent(selected)}`)
      .then((response) => (response.ok ? response.json() : null))
      .then((body) => {
        if (!ignore) setThread(body?.messages ?? []);
      })
      .catch(() => {
        if (!ignore) setThread([]);
      });
    return () => {
      ignore = true;
    };
  }, [token, selected]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setNotice("");
    const response = await fetch("/v1/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: username.trim(), password, screen: "books" }),
    });
    if (response.status === 409) {
      setNotice("This user is already signed in.");
      return;
    }
    if (response.status === 403) {
      setNotice("This sign-in is for the till.");
      return;
    }
    if (!response.ok) {
      setNotice("Those details are not recognised.");
      return;
    }
    const body = await response.json();
    localStorage.setItem(KEY, body.token);
    setToken(body.token);
    if (body.warehouse_name) setWarehouse(body.warehouse_name);
    setReady(true);
    setPassword("");
  }

  function leave() {
    if (token) {
      void fetch("/v1/logout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token }),
      });
    }
    localStorage.removeItem(KEY);
    setToken(null);
    setReady(false);
    setBooks(null);
    setSelected(null);
    setView("books");
    setNotice("");
  }

  if (!ready) {
    return (
      <main className="yard">
        <section className="gate">
          <p className="role">Warehouse manager</p>
          <h1>{warehouse}</h1>
          {token && (
            <button className="continue" type="button" onClick={() => setReady(true)}>
              <strong>Continue</strong>
              <span>{warehouse} is already open</span>
            </button>
          )}
          <form className="code-form" onSubmit={(event) => void submit(event)}>
            <input
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              aria-label="Username"
              placeholder="Username"
              autoCapitalize="none"
              autoCorrect="off"
              autoComplete="username"
            />
            <input
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              aria-label="Password"
              placeholder="Password"
              type="password"
              autoComplete="current-password"
            />
            <button className="gate-go" type="submit">
              Log in
            </button>
          </form>
          {notice && <p className="notice">{notice}</p>}
        </section>
      </main>
    );
  }

  const accounts = books?.accounts ?? [];
  const sales = accountBalance(accounts, "SALES");
  const cash = accountBalance(accounts, "CASH");
  const owed = accountBalance(accounts, "AR");
  const gst = round2(accountBalance(accounts, "CGST") + accountBalance(accounts, "SGST"));
  const cogs = accountBalance(accounts, "COGS");
  const deliveryIncome = accountBalance(accounts, "DELIVERY");
  const discount = accounts.find((row) => row.account_code === "DISC")?.debit ?? 0;
  const revenue = round2(sales + deliveryIncome);
  const gross = round2(revenue - discount - cogs);
  const margin = revenue > 0 ? Math.round((gross / revenue) * 1000) / 10 : 0;
  const shopsOnBooks = shopStats(books?.journal ?? []);
  const busiest = shopsOnBooks[0];
  const journalShops = [...new Set((books?.journal ?? []).map((line) => line.shop_name).filter(Boolean))].sort();
  const journalAccounts = [...new Set((books?.journal ?? []).map((line) => line.account_name))].sort();
  const journalMemos = [...new Set((books?.journal ?? []).map((line) => line.memo))].sort();
  const journalLines = (books?.journal ?? []).filter((line) => {
    if (journalAccount !== "all" && line.account_name !== journalAccount) return false;
    if (journalShop !== "all" && line.shop_name !== journalShop) return false;
    if (journalMemo !== "all" && line.memo !== journalMemo) return false;
    return true;
  });
  const journalDebit = round2(journalLines.reduce((sum, line) => sum + line.debit, 0));
  const journalCredit = round2(journalLines.reduce((sum, line) => sum + line.credit, 0));
  const shownAccounts = accounts.filter((row) => {
    if (accountKind !== "all" && row.kind !== accountKind) return false;
    const query = accountQuery.trim().toLowerCase();
    if (query && !`${row.account_name} ${row.account_code}`.toLowerCase().includes(query)) return false;
    return true;
  });
  const shops = [...new Set(books?.orders.map((row) => row.shop_name) ?? [])].sort();
  const statuses = [...new Set(books?.orders.map((row) => row.status) ?? [])].sort();
  const visible = (books?.orders ?? []).filter((row) => {
    if (shopFilter !== "all" && row.shop_name !== shopFilter) return false;
    if (statusFilter !== "all" && row.status !== statusFilter) return false;
    if (dueFrom && row.due_date < dueFrom) return false;
    if (dueTo && row.due_date > dueTo) return false;
    return true;
  });
  const order = visible.find((row) => row.order_code === selected) ?? null;

  return (
    <div className="erp warehouse">
      <nav>
        <div className="nav-brand">
          <p className="role">Manager</p>
          <strong>{warehouse}</strong>
        </div>
        <div className="nav-links">
          <span>Warehouse</span>
          {(
            [
              ["books", "Overview"],
              ["orders", "Orders"],
            ] as const
          ).map(([id, label]) => (
            <button key={id} type="button" className={view === id ? "active" : ""} onClick={() => setView(id)}>
              {label}
            </button>
          ))}
          <span>Money</span>
          {(
            [
              ["journal", "Journal"],
              ["accounts", "Accounts"],
            ] as const
          ).map(([id, label]) => (
            <button key={id} type="button" className={view === id ? "active" : ""} onClick={() => setView(id)}>
              {label}
            </button>
          ))}
        </div>
        <button className="nav-out" type="button" onClick={leave}>Log out</button>
      </nav>
      <main className="sheet">
        <section className={view === "journal" || view === "accounts" ? "scene bank" : "scene floor"}>
          <div>
            <p>{view === "journal" ? "Journal" : view === "accounts" ? "Accounts" : "Overview"}</p>
            <h1>{view === "journal" ? "Double entry" : view === "accounts" ? "Chart of accounts" : warehouse}</h1>
          </div>
        </section>
        {error && <p className="notice">{error}</p>}
        {books && view === "books" && (
          <>
            <div className="figures">
              <article className="figure">
                <span>Sales</span>
                <b>{rupee.format(sales)}</b>
              </article>
              <article className="figure">
                <span>Cash</span>
                <b>{rupee.format(cash)}</b>
              </article>
              <article className="figure due">
                <span>Accounts receivable</span>
                <b>{rupee.format(owed)}</b>
              </article>
              <article className="figure">
                <span>GST payable</span>
                <b>{rupee.format(gst)}</b>
              </article>
              <article className="figure">
                <span>Gross profit</span>
                <b>{rupee.format(gross)}</b>
              </article>
              <article className="figure">
                <span>Margin</span>
                <b>{margin}%</b>
              </article>
            </div>
            <div className="analysis">
              <section className="panel">
                <h2>Collected against what is still owed</h2>
                <div className="share-bar" aria-hidden="true">
                  <span style={{ flex: Math.max(cash, 0.01) }} />
                  <span className="owed" style={{ flex: Math.max(owed, 0.01) }} />
                </div>
                <p className="kept">Cash {rupee.format(cash)} · Receivable {rupee.format(owed)}</p>
              </section>
              <section className="panel">
                <h2>By shop</h2>
                {shopsOnBooks.length === 0 && <p className="kept">No entry yet.</p>}
                {shopsOnBooks.map((row) => {
                  const width = busiest ? Math.max(8, Math.round(((row.sales + row.cash) / Math.max(busiest.sales + busiest.cash, 1)) * 100)) : 0;
                  return (
                    <div className="bar-row" key={row.shop}>
                      <div className="bar-label">
                        <strong>{row.shop}</strong>
                        <span>Sales {rupee.format(row.sales)} · Owed {rupee.format(row.owed)} · Cash {rupee.format(row.cash)}</span>
                      </div>
                      <div className="meter"><span style={{ width: `${width}%` }} /></div>
                    </div>
                  );
                })}
              </section>
            </div>
            <section className="panel">
              <h2>How the profit is built</h2>
              <div className="rows profit">
                <div><span>Goods sold</span><strong>{rupee.format(sales)}</strong></div>
                <div><span>Delivery income</span><strong>{rupee.format(deliveryIncome)}</strong></div>
                <div><span>Discount given</span><strong>{rupee.format(discount)}</strong></div>
                <div><span>Cost of goods</span><strong>{rupee.format(cogs)}</strong></div>
                <div><span>Gross profit</span><strong>{rupee.format(gross)}</strong></div>
              </div>
            </section>
          </>
        )}
        {books && view === "orders" && (
          <div className="order-board">
            <section className="filters">
              <select aria-label="Shop" value={shopFilter} onChange={(event) => setShopFilter(event.target.value)}>
                <option value="all">All shops</option>
                {shops.map((name) => (
                  <option key={name} value={name}>{name}</option>
                ))}
              </select>
              <select aria-label="Status" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
                <option value="all">Any status</option>
                {statuses.map((status) => (
                  <option key={status} value={status}>{statusLabel(status)}</option>
                ))}
              </select>
              <input aria-label="Due from" type="date" value={dueFrom} onChange={(event) => setDueFrom(event.target.value)} />
              <input aria-label="Due to" type="date" value={dueTo} onChange={(event) => setDueTo(event.target.value)} />
            </section>
            {books.orders.length === 0 && (
              <section className="card speak">
                <h2>No refill has been confirmed yet.</h2>
              </section>
            )}
            {books.orders.length > 0 && visible.length === 0 && (
              <section className="card speak">
                <h2>No order matches these filters.</h2>
              </section>
            )}
            {visible.map((row) => (
              <article className="card slip" key={row.order_code}>
                <button className="item" type="button" onClick={() => setSelected(selected === row.order_code ? null : row.order_code)}>
                  <GoodsPhoto name={row.product_name} />
                  <div className="item-copy">
                    <strong>{row.shop_name}</strong>
                    <span>
                      {row.qty} {unitLabel(row.unit)} {row.product_name}
                    </span>
                  </div>
                </button>
                <div className="rows">
                  <div>
                    <span>Total</span>
                    <strong>{rupee.format(row.total)}</strong>
                  </div>
                  <div>
                    <span>Due</span>
                    <strong>{dueLabel(row.due_date)}</strong>
                  </div>
                  <div>
                    <span>Payment</span>
                    <strong>{row.term_code === "COD" || row.status === "closed" ? "Received" : "Due"}</strong>
                  </div>
                  <div>
                    <span>Status</span>
                    <strong>{statusLabel(row.status)}</strong>
                  </div>
                </div>
                {order?.order_code === row.order_code && (
                  <>
                  <ul className="history">
                    <li>Reference {row.order_code}. Version {row.version}. {termLabel(row.term_code)}.</li>
                    {books.events
                      .filter((event) => event.order_code === row.order_code)
                      .map((event) => (
                        <li key={`${event.order_code}-${event.version}`}>
                          Version {event.version}, {event.event_type}.{" "}
                          {event.before_total == null ? "Opened at" : `From ${rupee.format(event.before_total)} to`}{" "}
                          {rupee.format(event.after_total)}.
                        </li>
                      ))}
                    <li>
                      Goods {rupee.format(row.goods_ex_gst)}, discount {rupee.format(row.discount)}, delivery{" "}
                      {rupee.format(row.delivery_ex_gst)}, GST {rupee.format(row.cgst + row.sgst)}.
                    </li>
                  </ul>
                  {thread && thread.length > 0 && <ChatThread lines={thread} shopLabel="Shop" />}
                  </>
                )}
              </article>
            ))}
          </div>
        )}
        {books && view === "journal" && (
          <>
            <section className="filters">
              <select aria-label="Account" value={journalAccount} onChange={(event) => setJournalAccount(event.target.value)}>
                <option value="all">All accounts</option>
                {journalAccounts.map((name) => (
                  <option key={name} value={name}>{name}</option>
                ))}
              </select>
              <select aria-label="Shop" value={journalShop} onChange={(event) => setJournalShop(event.target.value)}>
                <option value="all">All shops</option>
                {journalShops.map((name) => (
                  <option key={name} value={name}>{name}</option>
                ))}
              </select>
              <select aria-label="Entry" value={journalMemo} onChange={(event) => setJournalMemo(event.target.value)}>
                <option value="all">All entries</option>
                {journalMemos.map((name) => (
                  <option key={name} value={name}>{name}</option>
                ))}
              </select>
            </section>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Entry</th>
                    <th>Account</th>
                    <th>Shop</th>
                    <th>Order</th>
                    <th className="num">Debit</th>
                    <th className="num">Credit</th>
                  </tr>
                </thead>
                <tbody>
                  {journalLines.map((line) => (
                    <tr key={`${line.journal_id}-${line.line_no}`}>
                      <td>{line.memo}</td>
                      <td>{line.account_name}</td>
                      <td>{line.shop_name}</td>
                      <td>{line.order_code ?? "Opening"}</td>
                      <td className="num">{line.debit ? rupee.format(line.debit) : ""}</td>
                      <td className="num">{line.credit ? rupee.format(line.credit) : ""}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr>
                    <th colSpan={4}>Shown lines</th>
                    <th className="num">{rupee.format(journalDebit)}</th>
                    <th className="num">{rupee.format(journalCredit)}</th>
                  </tr>
                </tfoot>
              </table>
            </div>
          </>
        )}
        {books && view === "accounts" && (
          <>
            <section className="filters">
              <select aria-label="Account type" value={accountKind} onChange={(event) => setAccountKind(event.target.value)}>
                <option value="all">All types</option>
                <option value="asset">Asset</option>
                <option value="liability">Liability</option>
                <option value="income">Income</option>
                <option value="expense">Expense</option>
              </select>
              <input
                aria-label="Find an account"
                placeholder="Find an account"
                value={accountQuery}
                onChange={(event) => setAccountQuery(event.target.value)}
              />
            </section>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Account</th>
                    <th>Type</th>
                    <th className="num">Debit</th>
                    <th className="num">Credit</th>
                    <th className="num">Balance</th>
                  </tr>
                </thead>
                <tbody>
                  {shownAccounts.map((row) => (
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
          </>
        )}
      </main>
    </div>
  );
}
