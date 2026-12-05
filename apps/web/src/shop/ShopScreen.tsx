import { useEffect, useRef, useState, type PointerEvent } from "react";

type Money = {
  goods_ex_gst: number;
  discount: number;
  delivery_ex_gst: number;
  cgst: number;
  sgst: number;
  total: number;
};

type Payment = {
  term_code: string;
  due_days: number;
  due_date: string;
  kind: string;
};

type Card = {
  kind: string;
  product: string | null;
  qty: number | null;
  unit: string | null;
  days: number | null;
  money: Money | null;
  payment: Payment | null;
  order_code: string | null;
  version: number | null;
  difference: number | null;
  previous_qty: number | null;
  balance: number | null;
  limit: number | null;
};

type Turn = {
  reply_text: string;
  phase: string;
  order_code: string | null;
  language?: string;
  transcript?: string;
  card?: Card | null;
};

const SHOPS = [
  {
    code: "anna-nagar",
    label: "Anna Nagar",
    address: "Anna Nagar, Chennai",
    gstin: "33AAAAA0000A1Z1",
    term: "14 day credit",
    detail: "Limit Rs 20,000. Already owes Rs 19,500, so a normal rice order is refused.",
  },
  {
    code: "t-nagar",
    label: "T Nagar",
    address: "T Nagar, Chennai",
    gstin: "33BBBBB0000B1Z2",
    term: "Cash on delivery",
    detail: "2% off the goods. Limit Rs 5,000. Nothing outstanding. This is the happy path.",
  },
];

const TERMS: Record<string, string> = {
  COD: "Cash on delivery",
  NET7: "Pay in 7 days",
  NET10: "Pay in 10 days",
  NET14: "Pay in 14 days",
  NET21: "Pay in 21 days",
  ADVANCE: "Pay before dispatch",
};

const PHASE: Record<string, string> = {
  collecting: "Say the refill",
  awaiting_summary_yes: "Waiting for a clear yes",
  quoted: "Price is ready. Say yes to place it",
  quoted_amendment: "New price is ready. Say yes to update",
  awaiting_amend_yes: "Confirm the change. The term stays",
  placed: "Order placed",
  needs_manager: "Waiting for the desk",
  closed: "Closed",
  locked: "Sign in",
};

const rupee = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2 });

function inr(value: number) {
  return rupee.format(value);
}

function dueLabel(iso: string) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

function title(value: string) {
  return value.slice(0, 1).toUpperCase() + value.slice(1);
}

function shopBy(code: string | null) {
  return SHOPS.find((item) => item.code === code) ?? null;
}

export function ShopScreen() {
  const [shop, setShop] = useState<string | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [text, setText] = useState("I want 10 kg rice within 2 days");
  const [reply, setReply] = useState("Choose the shop for this till.");
  const [heard, setHeard] = useState("");
  const [phase, setPhase] = useState("locked");
  const [card, setCard] = useState<Card | null>(null);
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [notice, setNotice] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const started = useRef(0);

  useEffect(() => {
    const saved = localStorage.getItem("refill_token");
    const savedShop = localStorage.getItem("refill_shop");
    if (!saved || !savedShop) return;
    fetch(`/v1/sessions/current?token=${saved}`)
      .then((response) => (response.ok ? response.json() : null))
      .then((body) => {
        if (!body) {
          localStorage.removeItem("refill_token");
          localStorage.removeItem("refill_shop");
          return;
        }
        setToken(saved);
        setShop(savedShop);
        setPhase(body.phase);
        setReply(`${shopBy(savedShop)?.label ?? "This shop"} is still signed in on this till.`);
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!window.speechSynthesis) return;
    window.speechSynthesis.getVoices();
    const load = () => window.speechSynthesis.getVoices();
    window.speechSynthesis.addEventListener("voiceschanged", load);
    return () => window.speechSynthesis.removeEventListener("voiceschanged", load);
  }, []);

  useEffect(() => {
    if (!token || phase !== "needs_manager") return;
    const timer = window.setInterval(() => {
      fetch(`/v1/sessions/current?token=${token}`)
        .then((response) => (response.ok ? response.json() : null))
        .then((body) => {
          if (!body || body.phase === "needs_manager") return;
          setPhase(body.phase);
          setReply(body.order_code ? `The desk updated ${body.order_code}.` : "The desk answered.");
        })
        .catch(() => undefined);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [token, phase]);

  function speak(body: Turn) {
    if (!body.reply_text || !window.speechSynthesis) return;
    const lang = body.language === "ta" ? "ta-IN" : body.language === "hi" ? "hi-IN" : "en-IN";
    const utterance = new SpeechSynthesisUtterance(body.reply_text);
    utterance.lang = lang;
    utterance.rate = 0.92;
    const voices = window.speechSynthesis.getVoices();
    const wanted = lang.toLowerCase();
    const voice =
      voices.find((item) => item.lang.toLowerCase().replace("_", "-") === wanted) ??
      voices.find((item) => item.lang.toLowerCase().replace("_", "-").startsWith(wanted.slice(0, 2)));
    if (voice) utterance.voice = voice;
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utterance);
  }

  function lock(message: string) {
    localStorage.removeItem("refill_token");
    localStorage.removeItem("refill_shop");
    setToken(null);
    setShop(null);
    setReady(false);
    setCard(null);
    setHeard("");
    setPhase("locked");
    setReply(message);
  }

  function applyTurn(body: Turn) {
    setReply(body.reply_text);
    setHeard(body.transcript ?? "");
    setPhase(body.phase);
    if (body.card) setCard(body.card);
    setNotice("");
    speak(body);
  }

  async function choose(code: string) {
    setNotice("");
    const response = await fetch("/v1/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ shop_code: code }),
    });
    if (!response.ok) {
      setNotice("That shop is not on this till.");
      return;
    }
    const body = await response.json();
    localStorage.setItem("refill_token", body.token);
    localStorage.setItem("refill_shop", code);
    setToken(body.token);
    setShop(code);
    setPhase(body.phase);
    setCard(null);
    setHeard("");
    setReady(true);
    const name = shopBy(code)?.label;
    setReply(`${name} is signed in. Hold the button and say the refill.`);
  }

  function signOut() {
    window.speechSynthesis?.cancel();
    lock("This till is signed out. Choose the shop again.");
  }

  async function sendAudio(blob: Blob) {
    if (!token) return;
    setBusy(true);
    const form = new FormData();
    form.set("token", token);
    form.set("client_turn_id", crypto.randomUUID());
    form.set("audio", blob, "clip.webm");
    const response = await fetch("/v1/turns/audio", { method: "POST", body: form });
    setBusy(false);
    if (response.status === 401) {
      lock("The till slept for 30 minutes. Sign in again.");
      return;
    }
    if (response.status === 503) {
      setNotice("Voice is not ready. Type the refill and press Send typed line.");
      return;
    }
    applyTurn((await response.json()) as Turn);
  }

  function mimeType() {
    const types = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
    return types.find((item) => MediaRecorder.isTypeSupported(item)) ?? "";
  }

  async function pointerDown(event: PointerEvent<HTMLButtonElement>) {
    event.preventDefault();
    if (!token || busy || listening) return;
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch {
      setNotice("The microphone is blocked. Allow it, or send a typed line.");
      return;
    }
    const mime = mimeType();
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    chunks.current = [];
    rec.ondataavailable = (item) => {
      if (item.data.size) chunks.current.push(item.data);
    };
    rec.onstop = () => {
      stream.getTracks().forEach((track) => track.stop());
      const blob = new Blob(chunks.current, { type: rec.mimeType || "audio/webm" });
      const held = performance.now() - started.current;
      if (held < 400 || blob.size < 800) {
        setNotice("Hold the button a little longer, then say the refill.");
        return;
      }
      void sendAudio(blob);
    };
    window.speechSynthesis?.cancel();
    started.current = performance.now();
    rec.start();
    recorder.current = rec;
    setListening(true);
    event.currentTarget.setPointerCapture(event.pointerId);
    window.setTimeout(() => {
      if (recorder.current === rec && rec.state === "recording") rec.stop();
    }, 20000);
  }

  function pointerUp() {
    const rec = recorder.current;
    setListening(false);
    if (rec && rec.state === "recording") rec.stop();
  }

  async function sendText() {
    if (!token || busy || !text.trim()) return;
    setBusy(true);
    const response = await fetch("/v1/turns", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, text, client_turn_id: crypto.randomUUID() }),
    });
    setBusy(false);
    if (response.status === 401) {
      lock("The till slept for 30 minutes. Sign in again.");
      return;
    }
    applyTurn((await response.json()) as Turn);
  }

  const current = shopBy(shop);
  const showSlip = card && card.kind !== "ask";

  if (!ready) {
    return (
      <main className="gate">
        <header className="gate-head">
          <p className="eyebrow">Warehouse refill</p>
          <h1>Sign in this till</h1>
          <p>One tap for the shop. This device remembers it for 30 minutes. There is no password.</p>
        </header>
        {token && current && (
          <button className="continue" type="button" onClick={() => setReady(true)}>
            <strong>Continue as {current.label}</strong>
            <span>Already signed in on this till</span>
          </button>
        )}
        <div className="shop-list">
          {SHOPS.map((item) => (
            <button key={item.code} className="shop-card" type="button" onClick={() => choose(item.code)}>
              <span className="chip">{item.term}</span>
              <strong>{item.label}</strong>
              <span>{item.address}</span>
              <span className="gstin">GSTIN {item.gstin}</span>
              <em>{item.detail}</em>
            </button>
          ))}
        </div>
        {notice && <p className="notice">{notice}</p>}
        <footer className="gate-links">
          <a href="/erp">Books</a>
          <a href="/manager">Desk</a>
        </footer>
      </main>
    );
  }

  return (
    <main className={showSlip ? "floor with-slip" : "floor"}>
      <header className="floor-bar">
        <div>
          <p className="eyebrow">{current?.term}</p>
          <h1>{current?.label}</h1>
        </div>
        <button className="text-button" type="button" onClick={signOut}>
          Sign out
        </button>
      </header>
      <p className="status">{PHASE[phase] ?? phase}</p>
      <h2 className="spoken">{reply}</h2>
      {heard && <p className="heard">Heard: {heard}</p>}
      {notice && <p className="notice">{notice}</p>}
      {showSlip && card && <Receipt card={card} />}
      <div className="composer">
        <button
          className={listening ? "hold live" : "hold"}
          type="button"
          onPointerDown={pointerDown}
          onPointerUp={pointerUp}
          onPointerCancel={pointerUp}
          disabled={busy}
        >
          {busy ? "One moment" : listening ? "Listening" : "Hold to talk"}
        </button>
        <details className="typed">
          <summary>Type instead</summary>
          <textarea value={text} onChange={(event) => setText(event.target.value)} aria-label="What to refill" />
          <button className="ghost send" type="button" onClick={sendText} disabled={busy}>
            Send typed line
          </button>
        </details>
        <nav className="floor-links">
          <a href="/erp">Books</a>
          <a href="/manager">Desk</a>
        </nav>
      </div>
    </main>
  );
}

function Receipt({ card }: { card: Card }) {
  const placed = card.kind === "placed" || card.kind === "updated";
  const days = card.days === 1 ? "1 day" : card.days ? `${card.days} days` : "";
  return (
    <article className={placed ? "slip placed" : "slip"}>
      {placed && <p className="thanks">Okay, thank you.</p>}
      {card.kind === "blocked" && <p className="thanks warn">Not placed</p>}
      {card.order_code && (
        <p className="order-code">
          {card.order_code}
          {card.version ? ` · version ${card.version}` : ""}
        </p>
      )}
      {card.product && (
        <p className="line-main">
          <span>{title(card.product)}</span>
          <span>
            {card.qty} {card.unit}
          </span>
        </p>
      )}
      {card.kind === "amend" && card.previous_qty != null && (
        <p className="quiet">
          Change from {card.previous_qty} {card.unit}. The payment term stays.
        </p>
      )}
      {days && <p className="quiet">Warehouse delivery in {days}</p>}
      {card.kind === "blocked" && card.balance != null && card.limit != null && (
        <p className="quiet">
          Owes {inr(card.balance)}. Limit {inr(card.limit)}.
        </p>
      )}
      {card.money && (
        <dl className="totals">
          <div>
            <dt>Goods</dt>
            <dd>{inr(card.money.goods_ex_gst)}</dd>
          </div>
          <div>
            <dt>Discount</dt>
            <dd>{inr(card.money.discount)}</dd>
          </div>
          <div>
            <dt>Delivery</dt>
            <dd>{inr(card.money.delivery_ex_gst)}</dd>
          </div>
          <div>
            <dt>CGST</dt>
            <dd>{inr(card.money.cgst)}</dd>
          </div>
          <div>
            <dt>SGST</dt>
            <dd>{inr(card.money.sgst)}</dd>
          </div>
          <div className="grand">
            <dt>Total</dt>
            <dd>{inr(card.money.total)}</dd>
          </div>
        </dl>
      )}
      {card.payment && (
        <p className="pay">
          <span>{TERMS[card.payment.term_code] ?? card.payment.term_code}</span>
          <span>Due {dueLabel(card.payment.due_date)}</span>
        </p>
      )}
      {card.kind === "updated" && card.difference != null && (
        <p className="quiet">Same order. Difference {inr(card.difference)}.</p>
      )}
      {card.kind === "summary" && <p className="quiet">Nothing is checked until you say yes.</p>}
      {card.kind === "quote" && <p className="quiet">Say yes once more and the order is written.</p>}
    </article>
  );
}
