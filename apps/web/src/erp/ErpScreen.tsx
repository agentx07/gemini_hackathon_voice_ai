import { useEffect, useState, type FormEvent } from "react";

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

type View = "books" | "orders" | "journal" | "accounts" | "chats";

type ChatLine = {
  role: "shopkeeper" | "agent";
  text: string;
  text_en: string;
  language: string;
  shop_code: string;
  order_code: string | null;
  at: string;
};

function withEnglish(text: string, english: string, language: string) {
  const en = (english ?? "").trim();
  if (!en || language === "en" || en.toLowerCase() === text.trim().toLowerCase()) return text;
  return `${text} (${en})`;
}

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

export function ErpScreen() {
  const [token, setToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [warehouse, setWarehouse] = useState("Chennai warehouse");
  const [code, setCode] = useState("");
  const [notice, setNotice] = useState("");
  const [books, setBooks] = useState<Books | null>(null);
  const [error, setError] = useState("");
  const [view, setView] = useState<View>("books");
  const [selected, setSelected] = useState<string | null>(null);

  const [chats, setChats] = useState<ChatLine[]>([]);
  const [chatShop, setChatShop] = useState("");

  useEffect(() => {
    document.title = warehouse;
  }, [warehouse]);

  useEffect(() => {
    if (!token || !ready || view !== "chats") return;
    const load = () =>
      fetch(`/v1/chat/manager?token=${token}&limit=300${chatShop ? `&shop_code=${chatShop}` : ""}`)
        .then((response) => (response.ok ? response.json() : null))
        .then((body) => {
          if (body?.messages) setChats(body.messages as ChatLine[]);
        })
        .catch(() => undefined);
    void load();
    const timer = window.setInterval(load, 5000);
    return () => window.clearInterval(timer);
  }, [token, ready, view, chatShop]);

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

  async function submit(event: FormEvent) {
    event.preventDefault();
    setNotice("");
    const response = await fetch("/v1/manager", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code }),
    });
    if (!response.ok) {
      setNotice("That manager code is not recognised.");
      return;
    }
    const body = await response.json();
    localStorage.setItem(KEY, body.token);
    setToken(body.token);
    if (body.warehouse_name) setWarehouse(body.warehouse_name);
    setReady(true);
    setCode("");
  }

  function leave() {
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
      <main className="phone splash-page">
        <section className="splash">
          <span className="logo">R</span>
          <h1>{warehouse}</h1>
          <p>Manager code first. The shop till does not open these books.</p>
          {token && (
            <button className="continue" type="button" onClick={() => setReady(true)}>
              <strong>Continue</strong>
              <span>{warehouse} is already signed in</span>
            </button>
          )}
          <form className="code-form" onSubmit={(event) => void submit(event)}>
            <input
              value={code}
              onChange={(event) => setCode(event.target.value)}
              aria-label="Manager code"
              placeholder="Manager code"
              autoCapitalize="none"
              autoCorrect="off"
              type="password"
            />
            <button className="hold" type="submit">
              Open books
            </button>
          </form>
          {notice && <p className="notice">{notice}</p>}
        </section>
      </main>
    );
  }

  const ar = books?.accounts.find((row) => row.account_code === "AR");
  const sales = books?.accounts.find((row) => row.account_code === "SALES");
  const order = books?.orders.find((row) => row.order_code === selected) ?? null;

  return (
    <main className="phone">
      <header className="bar">
        <div className="bar-inner">
          <div className="brand">
            <span className="logo">R</span>
            <strong>{warehouse}</strong>
          </div>
          <button className="pill" type="button" onClick={leave}>
            Log out
          </button>
        </div>
      </header>
      <div className="stack">
        <p className="status">Books</p>
        <div className="switch" role="tablist" aria-label="Books">
          {(
            [
              ["books", "Overview"],
              ["orders", "Orders"],
              ["journal", "Journal"],
              ["accounts", "Accounts"],
              ["chats", "Chats"],
            ] as const
          ).map(([id, label]) => (
            <button key={id} type="button" className={view === id ? "on" : ""} onClick={() => setView(id)}>
              {label}
            </button>
          ))}
        </div>
        {error && <p className="notice">{error}</p>}
        {books && view === "books" && (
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
            <section className="card speak">
              <h2>A refill is written here only after the shop says yes to the price.</h2>
            </section>
          </>
        )}
        {books && view === "orders" && (
          <>
            {books.orders.length === 0 && (
              <section className="card speak">
                <h2>No refill has been confirmed yet.</h2>
              </section>
            )}
            {books.orders.map((row) => (
              <article className="card slip" key={row.order_code}>
                <p className="order-code">
                  {row.order_code} · version {row.version}
                </p>
                <button className="item" type="button" onClick={() => setSelected(selected === row.order_code ? null : row.order_code)}>
                  <span className={`swatch ${row.product_name.toLowerCase()}`} aria-hidden="true">
                    {row.product_name.slice(0, 1)}
                  </span>
                  <div className="item-copy">
                    <strong>{row.product_name}</strong>
                    <span>
                      {row.qty} {row.unit === "l" ? "litre" : row.unit} · {row.shop_name}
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
                    <span>Term</span>
                    <strong>{row.term_code}</strong>
                  </div>
                </div>
                {order?.order_code === row.order_code && (
                  <ul className="history">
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
                )}
              </article>
            ))}
          </>
        )}
        {books && view === "journal" && (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Account</th>
                  <th>Shop</th>
                  <th className="num">Debit</th>
                  <th className="num">Credit</th>
                </tr>
              </thead>
              <tbody>
                {books.journal.map((line) => (
                  <tr key={`${line.journal_id}-${line.line_no}`}>
                    <td>
                      {line.account_name}
                      <div className="quiet">{line.memo}</div>
                    </td>
                    <td>{line.shop_name}</td>
                    <td className="num">{line.debit ? rupee.format(line.debit) : ""}</td>
                    <td className="num">{line.credit ? rupee.format(line.credit) : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {view === "chats" && (
          <>
            <select value={chatShop} onChange={(event) => setChatShop(event.target.value)} aria-label="Shop">
              {SHOP_FILTER.map((item) => (
                <option key={item.code} value={item.code}>
                  {item.label}
                </option>
              ))}
            </select>
            {chats.length === 0 && (
              <section className="card speak">
                <h2>No conversation yet.</h2>
              </section>
            )}
            <section className="card chat" aria-label="Conversations">
              {chats.map((line, index) => (
                <p className={`bubble ${line.role}`} key={`${line.at}-${index}`}>
                  <span className="who">
                    {line.role === "agent" ? "Warehouse" : "Shop"} · {line.shop_code}
                    {line.order_code ? ` · ${line.order_code}` : ""} · {new Date(line.at).toLocaleTimeString("en-IN")}
                  </span>
                  {withEnglish(line.text, line.text_en, line.language)}
                </p>
              ))}
            </section>
          </>
        )}
        {books && view === "accounts" && (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Account</th>
                  <th className="num">Balance</th>
                </tr>
              </thead>
              <tbody>
                {books.accounts.map((row) => (
                  <tr key={row.account_code}>
                    <td>
                      {row.account_name}
                      <div className="quiet">{row.kind}</div>
                    </td>
                    <td className="num">{rupee.format(row.balance)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </main>
  );
}
