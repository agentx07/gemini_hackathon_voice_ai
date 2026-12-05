import { useEffect, useState } from "react";

type Turn = {
  reply_text: string;
  phase: string;
  order_code: string | null;
};

const SHOPS = [
  { code: "anna-nagar", label: "Anna Nagar", note: "14 days. Already near the credit limit." },
  { code: "t-nagar", label: "T Nagar", note: "Cash on delivery. 2% off the goods." },
];

export function ShopScreen() {
  const [shop, setShop] = useState<string | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [text, setText] = useState("Mujhe 10 kg rice kal tak chahiye");
  const [reply, setReply] = useState("Choose the shop. Then hold the button and say the refill.");
  const [phase, setPhase] = useState("locked");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const saved = localStorage.getItem("refill_token");
    const savedShop = localStorage.getItem("refill_shop");
    if (!saved || !savedShop) return;
    fetch(`/v1/sessions/current?token=${saved}`)
      .then((response) => (response.ok ? response.json() : null))
      .then((body) => {
        if (!body) {
          localStorage.removeItem("refill_token");
          return;
        }
        setToken(saved);
        setShop(savedShop);
        setPhase(body.phase);
        setReply("The shop is still open. Hold the button and say the refill.");
      })
      .catch(() => undefined);
  }, []);

  async function choose(code: string) {
    const response = await fetch("/v1/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ shop_code: code }),
    });
    const body = await response.json();
    localStorage.setItem("refill_token", body.token);
    localStorage.setItem("refill_shop", code);
    setToken(body.token);
    setShop(code);
    setPhase(body.phase);
    const name = SHOPS.find((item) => item.code === code)?.label;
    setReply(`${name}. Hold the button and say what to refill.`);
  }

  async function hold() {
    if (!token || busy || !text.trim()) return;
    setBusy(true);
    const response = await fetch("/v1/turns", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, text, client_turn_id: crypto.randomUUID() }),
    });
    setBusy(false);
    if (response.status === 401) {
      localStorage.removeItem("refill_token");
      setToken(null);
      setShop(null);
      setPhase("locked");
      setReply("The screen slept for 30 minutes. Tap the shop again.");
      return;
    }
    const body = (await response.json()) as Turn;
    setReply(body.reply_text);
    setPhase(body.phase);
  }

  const shopName = SHOPS.find((item) => item.code === shop)?.label;

  return (
    <main className="shop">
      <header className="topbar">
        <span className="mark">Refill</span>
        <nav className="top-links">
          <a href="/erp">Books</a>
          <a href="/manager">Desk</a>
        </nav>
      </header>
      <p className="phase">{shopName ? `${shopName} · ${phase}` : "Shop floor"}</p>
      {!token && (
        <div className="choices">
          {SHOPS.map((item) => (
            <button key={item.code} className="choice" type="button" onClick={() => choose(item.code)}>
              <strong>{item.label}</strong>
              <span>{item.note}</span>
            </button>
          ))}
        </div>
      )}
      <p className="reply">{reply}</p>
      {token && (
        <div className="composer">
          <textarea value={text} onChange={(event) => setText(event.target.value)} aria-label="What to refill" />
          <button className="hold" type="button" onClick={hold} disabled={busy}>
            {busy ? "One moment" : "Hold to talk"}
          </button>
        </div>
      )}
    </main>
  );
}
