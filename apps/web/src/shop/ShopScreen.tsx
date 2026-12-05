import { useEffect, useRef, useState, type PointerEvent } from "react";

type Turn = {
  reply_text: string;
  phase: string;
  order_code: string | null;
  language?: string;
  transcript?: string;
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
  const [listening, setListening] = useState(false);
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

  function speak(body: Turn) {
    if (!body.reply_text || !window.speechSynthesis) return;
    const utterance = new SpeechSynthesisUtterance(body.reply_text);
    utterance.lang = body.language === "ta" ? "ta-IN" : body.language === "hi" ? "hi-IN" : "en-IN";
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utterance);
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
      localStorage.removeItem("refill_token");
      setToken(null);
      setShop(null);
      setPhase("locked");
      setReply("The screen slept for 30 minutes. Tap the shop again.");
      return;
    }
    if (response.status === 503) {
      setReply("The voice key is not in .env yet. Type the refill and press Send typed line.");
      return;
    }
    const body = (await response.json()) as Turn;
    setReply(body.transcript ? `Heard: ${body.transcript}. ${body.reply_text}` : body.reply_text);
    setPhase(body.phase);
    speak(body);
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
      setReply("The microphone is blocked. Allow the mic, or send a typed line.");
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
        setReply("Hold the button a little longer and say the refill.");
        return;
      }
      void sendAudio(blob);
    };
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
          <button className="ghost send" type="button" onClick={hold} disabled={busy}>
            Send typed line
          </button>
        </div>
      )}
    </main>
  );
}
