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

type TicketLine = { product: string; qty: number; unit: string };

type Card = {
  kind: string;
  product: string | null;
  qty: number | null;
  unit: string | null;
  days: number | null;
  lines?: TicketLine[];
  note?: string;
  arrives?: string | null;
  money: Money | null;
  payment: Payment | null;
  order_code: string | null;
  version: number | null;
  difference: number | null;
  previous_qty: number | null;
  balance: number | null;
  limit: number | null;
};

export type Msg = {
  role: "shopkeeper" | "agent";
  text: string;
  text_en: string;
  language: string;
  at: string;
};

// Native words first, then the English in brackets when the language is not English.
export function withEnglish(text: string, english: string | undefined, language: string | undefined) {
  const en = (english ?? "").trim();
  if (!en || language === "en" || en.toLowerCase() === text.trim().toLowerCase()) return text;
  return `${text} (${en})`;
}

type Turn = {
  reply_text: string;
  phase: string;
  order_code: string | null;
  language?: string;
  transcript?: string;
  transcript_en?: string;
  card?: Card | null;
};

const SHOPS = [
  { code: "anna-nagar", label: "Anna Nagar" },
  { code: "t-nagar", label: "T Nagar" },
  { code: "kilpauk", label: "Kilpauk" },
];

const CODES: Record<string, string> = {
  "anna-nagar": "anna-nagar",
  annanagar: "anna-nagar",
  "anna nagar": "anna-nagar",
  "t-nagar": "t-nagar",
  tnagar: "t-nagar",
  "t nagar": "t-nagar",
  kilpauk: "kilpauk",
};

const TERMS: Record<string, string> = {
  COD: "Cash on delivery",
  NET7: "Pay in 7 days",
  NET10: "Pay in 10 days",
  NET14: "Pay in 14 days",
  NET21: "Pay in 21 days",
  ADVANCE: "Pay before dispatch",
};

const UI: Record<string, { hold: string; listening: string; busy: string; heard: string; arrives: string; thanks: string; total: string; goods: string; delivery: string; gst: string; note: string; notPlaced: string; owes: string; sameOrder: string; waitYes: string; sayYes: string; phases: Record<string, string> }> = {
  en: {
    hold: "Hold to talk",
    listening: "Listening",
    busy: "One moment",
    heard: "Heard",
    arrives: "Arrives",
    thanks: "Okay, thank you",
    total: "Total",
    goods: "Goods",
    delivery: "Delivery",
    gst: "GST",
    note: "Note",
    notPlaced: "Not placed",
    owes: "Owes",
    sameOrder: "Same order. Difference",
    waitYes: "Nothing is checked until you say yes.",
    sayYes: "Say yes once more and the order is written.",
    phases: {
      collecting: "Say the refill",
      awaiting_summary_yes: "Waiting for a clear yes",
      quoted: "Price is ready. Say yes to place it",
      quoted_amendment: "New price is ready. Say yes to update",
      awaiting_amend_yes: "Confirm the change",
      placed: "Order placed",
      needs_manager: "Waiting for the desk",
      closed: "Closed",
      locked: "Sign in",
    },
  },
  hi: {
    hold: "बटन दबाएँ",
    listening: "सुन रहा हूँ",
    busy: "एक सेकंड",
    heard: "सुना",
    arrives: "आएगा",
    thanks: "ठीक है, शुक्रिया",
    total: "कुल",
    goods: "सामान",
    delivery: "डिलीवरी",
    gst: "GST",
    note: "नोट",
    notPlaced: "Nahi laga",
    owes: "Baaki",
    sameOrder: "Wahi order. Farq",
    waitYes: "Haan se pehle kuch check nahi hoga.",
    sayYes: "Ek baar haan boliye, order likh denge.",
    phases: {
      collecting: "ऑर्डर बोलिए",
      awaiting_summary_yes: "हाँ बोलिए",
      quoted: "कीमत तैयार है. हाँ बोलिए",
      quoted_amendment: "नई कीमत तैयार है",
      awaiting_amend_yes: "बदलाव पक्का कीजिए",
      placed: "ऑर्डर लग गया",
      needs_manager: "डेस्क का इंतज़ार",
      closed: "Band",
      locked: "Sign in",
    },
  },
  ta: {
    hold: "பட்டனைப் பிடியுங்கள்",
    listening: "கேட்கிறேன்",
    busy: "ஒரு நிமிடம்",
    heard: "கேட்டது",
    arrives: "வரும்",
    thanks: "சரி, நன்றி",
    total: "மொத்தம்",
    goods: "பொருள்",
    delivery: "டெலிவரி",
    gst: "GST",
    note: "குறிப்பு",
    notPlaced: "Confirm aagala",
    owes: "Baaki",
    sameOrder: "Adhe order. Vidhyasam",
    waitYes: "Sari nu solla varaikkum onnum check aagathu.",
    sayYes: "Innoru thadava sari nu sollunga.",
    phases: {
      collecting: "ஆர்டர் சொல்லுங்கள்",
      awaiting_summary_yes: "சரி என்று சொல்லுங்கள்",
      quoted: "விலை தயார். சரி என்று சொல்லுங்கள்",
      quoted_amendment: "புதிய விலை தயார்",
      awaiting_amend_yes: "மாற்றத்தை உறுதி செய்யுங்கள்",
      placed: "ஆர்டர் ஆச்சு",
      needs_manager: "டெஸ்க் பதிலுக்காக",
      closed: "Mudinjuchu",
      locked: "Sign in",
    },
  },
};

function copyFor(language: string) {
  return UI[language] ?? UI.en;
}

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
  const [messages, setMessages] = useState<Msg[]>([]);
  const [phase, setPhase] = useState("locked");
  const [card, setCard] = useState<Card | null>(null);
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [notice, setNotice] = useState("");
  const [language, setLanguage] = useState("en");
  const [code, setCode] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const started = useRef(0);
  const audioCtx = useRef<AudioContext | null>(null);
  const talking = useRef<AudioBufferSourceNode | null>(null);
  const queued = useRef<AudioBufferSourceNode[]>([]);
  const micStream = useRef<MediaStream | null>(null);
  // Gemini's voice has no speed setting, so it is sped up here. Pitch rises a little with speed.
  const [speed, setSpeed] = useState(() => Number(localStorage.getItem("refill_speed")) || 1.15);
  const speedRef = useRef(speed);
  speedRef.current = speed;
  const liveWs = useRef<WebSocket | null>(null);
  const liveStop = useRef<(() => void) | null>(null);
  const livePlayAt = useRef(0);
  const [live, setLive] = useState<"off" | "connecting" | "on">("off");
  const talkAbort = useRef<AbortController | null>(null);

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
        loadChat(saved);
        setReply(`${shopBy(savedShop)?.label ?? "This shop"} is still signed in on this till.`);
      })
      .catch(() => undefined);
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

  function unlockAudio() {
    const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctx) return;
    if (!audioCtx.current) audioCtx.current = new Ctx();
    if (audioCtx.current.state === "suspended") void audioCtx.current.resume();
  }

  function stopTalking() {
    talkAbort.current?.abort();
    talkAbort.current = null;
    for (const item of queued.current) {
      try {
        item.stop();
      } catch {
        /* already finished */
      }
    }
    queued.current = [];
    const node = talking.current;
    talking.current = null;
    try {
      node?.stop();
    } catch {
      /* the clip had already finished */
    }
    window.speechSynthesis?.cancel();
  }

  // Gemini voice: raw 24 kHz 16-bit PCM arrives in pieces and each piece is queued to play at once.
  async function playStream(body: Turn, ctx: AudioContext, controller: AbortController): Promise<boolean> {
    const response = await fetch("/v1/speak/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, text: body.reply_text, language: body.language || "en" }),
      signal: controller.signal,
    });
    if (!response.ok || !response.body) return false;
    const rate = Number(response.headers.get("X-Sample-Rate")) || 24000;
    const reader = response.body.getReader();
    let leftover = new Uint8Array(0);
    let playAt = 0;
    let got = false;
    for (;;) {
      const { done, value } = await reader.read();
      if (done || controller.signal.aborted) break;
      if (!value || !value.length) continue;
      const merged = new Uint8Array(leftover.length + value.length);
      merged.set(leftover);
      merged.set(value, leftover.length);
      const whole = merged.length - (merged.length % 2);
      leftover = merged.slice(whole);
      if (!whole) continue;
      const view = new DataView(merged.buffer, 0, whole);
      const samples = new Float32Array(whole / 2);
      for (let i = 0; i < samples.length; i++) samples[i] = view.getInt16(i * 2, true) / 32768;
      const buffer = ctx.createBuffer(1, samples.length, rate);
      buffer.copyToChannel(samples, 0);
      const node = ctx.createBufferSource();
      node.buffer = buffer;
      node.connect(ctx.destination);
      if (!got) playAt = ctx.currentTime + 0.06;
      playAt = Math.max(playAt, ctx.currentTime + 0.01);
      node.playbackRate.value = speedRef.current;
      node.start(playAt);
      playAt += buffer.duration / speedRef.current;
      queued.current.push(node);
      node.onended = () => {
        queued.current = queued.current.filter((item) => item !== node);
      };
      got = true;
    }
    return got;
  }

  async function speak(body: Turn) {
    if (!body.reply_text || !token) return;
    stopTalking();
    unlockAudio();
    const ctx = audioCtx.current;
    if (!ctx) return;
    const controller = new AbortController();
    talkAbort.current = controller;
    try {
      if (await playStream(body, ctx, controller)) return;
    } catch {
      if (controller.signal.aborted) return;
    }
    if (controller.signal.aborted) return;
    try {
      const response = await fetch("/v1/speak", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, text: body.reply_text, language: body.language || "en" }),
        signal: controller.signal,
      });
      if (!response.ok || controller.signal.aborted) return;
      const bytes = await response.arrayBuffer();
      if (controller.signal.aborted) return;
      const buffer = await ctx.decodeAudioData(bytes.slice(0));
      if (controller.signal.aborted) return;
      const node = ctx.createBufferSource();
      node.buffer = buffer;
      node.connect(ctx.destination);
      talking.current = node;
      node.onended = () => {
        if (talking.current === node) talking.current = null;
      };
      node.playbackRate.value = speedRef.current;
      node.start();
    } catch {
      /* a new clip cancelled this one, or the voice service was down */
    }
  }

  function releaseMic() {
    micStream.current?.getTracks().forEach((track) => track.stop());
    micStream.current = null;
  }

  function lock(message: string) {
    releaseMic();
    localStorage.removeItem("refill_token");
    localStorage.removeItem("refill_shop");
    setToken(null);
    setShop(null);
    setReady(false);
    setCard(null);
    setHeard("");
    setMessages([]);
    setPhase("locked");
    setLanguage("en");
    setReply(message);
  }

  function loadChat(sessionToken: string | null = token) {
    if (!sessionToken) return;
    fetch(`/v1/chat?token=${sessionToken}`)
      .then((response) => (response.ok ? response.json() : null))
      .then((body) => {
        if (body?.messages) setMessages(body.messages as Msg[]);
      })
      .catch(() => undefined);
  }

  // ---- Live mode: open mic, Gemini Live hears and speaks, the shopkeeper can cut in at any time ----
  const WORKLET = `class Tap extends AudioWorkletProcessor {
    process(inputs) { const ch = inputs[0] && inputs[0][0]; if (ch) this.port.postMessage(ch.slice(0)); return true; }
  }
  registerProcessor("tap", Tap);`;

  function schedulePcm(ctx: AudioContext, data: Uint8Array, rate: number) {
    const whole = data.length - (data.length % 2);
    if (!whole) return;
    const view = new DataView(data.buffer, data.byteOffset, whole);
    const samples = new Float32Array(whole / 2);
    for (let i = 0; i < samples.length; i++) samples[i] = view.getInt16(i * 2, true) / 32768;
    const buffer = ctx.createBuffer(1, samples.length, rate);
    buffer.copyToChannel(samples, 0);
    const node = ctx.createBufferSource();
    node.buffer = buffer;
    node.connect(ctx.destination);
    livePlayAt.current = Math.max(livePlayAt.current, ctx.currentTime + 0.04);
    node.playbackRate.value = speedRef.current;
    node.start(livePlayAt.current);
    livePlayAt.current += buffer.duration / speedRef.current;
    queued.current.push(node);
    node.onended = () => {
      queued.current = queued.current.filter((item) => item !== node);
    };
  }

  function stopLive(message = "") {
    const ws = liveWs.current;
    liveWs.current = null;
    if (ws && ws.readyState <= 1) ws.close();
    liveStop.current?.();
    liveStop.current = null;
    stopTalking();
    livePlayAt.current = 0;
    setLive("off");
    if (message) setNotice(message);
  }

  async function startLive() {
    if (!token || live !== "off") return;
    unlockAudio();
    stopTalking();
    setNotice("");
    setLive("connecting");
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
    } catch {
      setLive("off");
      setNotice("The microphone is blocked. Allow it, or hold the button.");
      return;
    }
    const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    const micCtx = new Ctx();
    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${protocol}://${window.location.host}/v1/live?token=${token}`);
    ws.binaryType = "arraybuffer";
    liveWs.current = ws;
    let inRate = 16000;
    let outRate = 24000;
    let stopped = false;
    const cleanup = () => {
      if (stopped) return;
      stopped = true;
      stream.getTracks().forEach((track) => track.stop());
      void micCtx.close();
    };
    liveStop.current = cleanup;

    ws.onmessage = async (event) => {
      if (event.data instanceof ArrayBuffer) {
        const ctx = audioCtx.current;
        if (ctx) schedulePcm(ctx, new Uint8Array(event.data), outRate);
        return;
      }
      const body = JSON.parse(event.data as string);
      if (body.type === "ready") {
        inRate = body.in_rate ?? 16000;
        outRate = body.out_rate ?? 24000;
        const blob = new URL(URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" })));
        await micCtx.audioWorklet.addModule(blob.href);
        const source = micCtx.createMediaStreamSource(stream);
        const tap = new AudioWorkletNode(micCtx, "tap");
        const ratio = micCtx.sampleRate / inRate;
        let carry = new Float32Array(0);
        tap.port.onmessage = (frame: MessageEvent<Float32Array>) => {
          if (ws.readyState !== 1) return;
          const input = new Float32Array(carry.length + frame.data.length);
          input.set(carry);
          input.set(frame.data, carry.length);
          const count = Math.floor(input.length / ratio);
          const out = new Int16Array(count);
          for (let i = 0; i < count; i++) {
            const sample = Math.max(-1, Math.min(1, input[Math.floor(i * ratio)]));
            out[i] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
          }
          carry = input.slice(Math.floor(count * ratio));
          if (count) ws.send(out.buffer);
        };
        source.connect(tap);
        setLive("on");
      } else if (body.type === "turn") {
        applyTurn(body as Turn, false);
      } else if (body.type === "heard") {
        setHeard(body.text as string);
      } else if (body.type === "interrupted") {
        stopTalking();
        livePlayAt.current = 0;
      } else if (body.type === "error") {
        if (body.code === 401) lock("The till slept for 30 minutes. Sign in again.");
        else stopLive(body.detail as string);
      }
    };
    ws.onclose = () => {
      if (liveWs.current === ws) {
        liveWs.current = null;
        cleanup();
        stopTalking();
        setLive("off");
      }
    };
    ws.onerror = () => stopLive("Live voice could not start. Hold the button instead.");
  }

  function applyTurn(body: Turn, speakIt = true) {
    if (body.reply_text) setReply(body.reply_text);
    if (body.language) setLanguage(body.language);
    setHeard(withEnglish(body.transcript ?? "", body.transcript_en, body.language));
    loadChat();
    window.setTimeout(loadChat, 2500); // the English line for the reply is added a moment later
    setPhase(body.phase);
    if (body.card) setCard(body.card);
    setNotice("");
    if (body.reply_text && speakIt) speak(body);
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
    setMessages([]);
    setReady(true);
    setReply("Hold the button and say the whole order. Rice, dal, oil, whatever you need.");
  }

  function signIn() {
    unlockAudio();
    const match = CODES[code.trim().toLowerCase()];
    if (!match) {
      setNotice("That shop code is not on this till.");
      return;
    }
    void choose(match);
  }

  function signOut() {
    releaseMic();
    stopLive();
    stopTalking();
    lock("This till is logged out. Choose the shop again.");
  }

  async function startAnother() {
    if (!token) return;
    stopTalking();
    const response = await fetch("/v1/sessions/new-order", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    });
    if (response.status === 401) {
      lock("The till slept for 30 minutes. Sign in again.");
      return;
    }
    if (!response.ok) return;
    setCard(null);
    setHeard("");
    setPhase("collecting");
    setReply(language === "hi" ? "नया ऑर्डर बोलिए." : language === "ta" ? "புதிய ஆர்டர் சொல்லுங்கள்." : "Say the next order.");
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
    const types = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
    return types.find((item) => MediaRecorder.isTypeSupported(item)) ?? "";
  }

  async function pointerDown(event: PointerEvent<HTMLButtonElement>) {
    event.preventDefault();
    unlockAudio();
    if (!token || busy || listening) return;
    // The mic stays open between presses (tracks are only switched off), so recording starts at once
    // and the first word is not lost to the browser's slow getUserMedia.
    let stream = micStream.current;
    if (!stream || stream.getAudioTracks().every((track) => track.readyState === "ended")) {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
        });
        micStream.current = stream;
      } catch {
        setNotice("The microphone is blocked. Allow it, or send a typed line.");
        return;
      }
    }
    stream.getAudioTracks().forEach((track) => (track.enabled = true));
    const mime = mimeType();
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: 64000 } : undefined);
    chunks.current = [];
    rec.ondataavailable = (item) => {
      if (item.data.size) chunks.current.push(item.data);
    };
    rec.onstop = () => {
      if (recorder.current === rec) stream.getAudioTracks().forEach((track) => (track.enabled = false));
      const blob = new Blob(chunks.current, { type: rec.mimeType || "audio/webm" });
      const held = performance.now() - started.current;
      if (held < 400 || blob.size < 800) {
        setNotice("Hold the button a little longer, then say the refill.");
        return;
      }
      void sendAudio(blob);
    };
    stopTalking();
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
    // Keep recording a moment after release so the last syllable is not clipped.
    if (rec && rec.state === "recording") {
      window.setTimeout(() => {
        if (rec.state === "recording") rec.stop();
      }, 250);
    }
  }

  async function sendText() {
    unlockAudio();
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
      <main className="phone splash-page">
        <section className="splash">
          <span className="logo">R</span>
          <h1>Say the order. The warehouse sends it.</h1>
          <p>Shop code first. Then hold the button and talk.</p>
          {token && current && (
            <button className="continue" type="button" onClick={() => setReady(true)}>
              <strong>Continue</strong>
              <span>This till is already signed in</span>
            </button>
          )}
          <form
            className="code-form"
            onSubmit={(event) => {
              event.preventDefault();
              signIn();
            }}
          >
            <input
              value={code}
              onChange={(event) => setCode(event.target.value)}
              aria-label="Shop code"
              placeholder="Shop code"
              autoCapitalize="none"
              autoCorrect="off"
            />
            <button className="hold" type="submit">
              Open till
            </button>
          </form>
          {notice && <p className="notice">{notice}</p>}
        </section>
      </main>
    );
  }

  return (
    <main className="phone">
      <header className="bar">
        <div className="bar-inner">
          <div className="brand">
            <span className="logo">R</span>
            <strong>{current?.label ?? "Refill"}</strong>
          </div>
          <select
            className="pill"
            aria-label="Voice speed"
            value={speed}
            onChange={(event) => {
              const next = Number(event.target.value);
              setSpeed(next);
              localStorage.setItem("refill_speed", String(next));
            }}
          >
            <option value={1}>Voice: normal</option>
            <option value={1.15}>Voice: fast</option>
            <option value={1.3}>Voice: faster</option>
          </select>
          <button className="pill" type="button" onClick={signOut}>
            {language === "hi" ? "लॉग आउट" : language === "ta" ? "வெளியேறு" : "Log out"}
          </button>
        </div>
      </header>
      <div className="stack">
        <p className="status">{copyFor(language).phases[phase] ?? phase}</p>
        <section className="card speak">
          <h2>{reply}</h2>
          {heard && <p className="heard">{copyFor(language).heard}: {heard}</p>}
        </section>
        {notice && <p className="notice">{notice}</p>}
        {showSlip && card && <Receipt card={card} language={language} />}
        {messages.length > 0 && (
          <section className="card chat" aria-label="Conversation">
            {messages.map((message, index) => (
              <p className={`bubble ${message.role}`} key={`${message.at}-${index}`}>
                <span className="who">{message.role === "agent" ? "Warehouse" : "You"}</span>
                {withEnglish(message.text, message.text_en, message.language)}
              </p>
            ))}
          </section>
        )}
        {phase !== "placed" && live === "off" && (
          <button className="send" type="button" onClick={() => void startLive()}>
            Talk live, hands free (use earphones)
          </button>
        )}
        {phase !== "placed" && (
          <details className="typed">
            <summary>Type instead</summary>
            <textarea value={text} onChange={(event) => setText(event.target.value)} aria-label="What to refill" />
            <button className="send" type="button" onClick={sendText} disabled={busy}>
              Send typed line
            </button>
          </details>
        )}
      </div>
      <footer className="dock">
        <div className="dock-inner">
        {phase === "placed" ? (
          <button className="hold" type="button" onClick={startAnother}>
            {language === "hi" ? "नया ऑर्डर" : language === "ta" ? "புதிய ஆர்டர்" : "New order"}
          </button>
        ) : live !== "off" ? (
          <button className="hold split live" type="button" onClick={() => stopLive()}>
            <span>{live === "connecting" ? "Connecting" : "Live. Just talk"}</span>
            <span>Tap to stop</span>
          </button>
        ) : (
          <button
            className={listening ? "hold split live" : card?.money ? "hold split" : "hold"}
            type="button"
            onPointerDown={pointerDown}
            onPointerUp={pointerUp}
            onPointerCancel={pointerUp}
            disabled={busy}
          >
            {card?.money && <span>{inr(card.money.total)}</span>}
            <span>{busy ? copyFor(language).busy : listening ? copyFor(language).listening : copyFor(language).hold}</span>
          </button>
        )}
        </div>
      </footer>
    </main>
  );
}

function Receipt({ card, language }: { card: Card; language: string }) {
  const placed = card.kind === "placed" || card.kind === "updated";
  const words = copyFor(language);
  return (
    <article className={placed ? "card slip placed" : "card slip"}>
      {placed && <p className="thanks">{words.thanks}</p>}
      {card.kind === "blocked" && <p className="thanks warn">{words.notPlaced}</p>}
      {card.order_code && (
        <p className="order-code">
          {card.order_code}
          {card.version ? ` · version ${card.version}` : ""}
        </p>
      )}
      {(card.lines && card.lines.length > 0
        ? card.lines
        : card.product
          ? [{ product: card.product, qty: card.qty ?? 0, unit: card.unit ?? "" }]
          : []
      ).map((item) => (
        <div className="item" key={`${item.product}-${item.qty}`}>
          <span className={`swatch ${item.product}`} aria-hidden="true">{title(item.product).slice(0, 1)}</span>
          <div className="item-copy">
            <strong>{title(item.product)}</strong>
            <span>
              {item.qty} {item.unit === "l" ? "litre" : item.unit}
            </span>
          </div>
        </div>
      ))}
      {card.note && <p className="quiet note">{words.note}: {card.note}</p>}
      {card.kind === "amend" && card.previous_qty != null && (
        <p className="quiet">
          Change from {card.previous_qty} {card.unit}. The payment term stays.
        </p>
      )}
      <div className="rows">
        {card.arrives && (
          <div>
            <span>{words.arrives}</span>
            <strong>{dueLabel(card.arrives)}</strong>
          </div>
        )}
        {card.money && (
          <>
            <div>
              <span>{words.goods}</span>
              <strong>{inr(card.money.goods_ex_gst)}</strong>
            </div>
            {card.money.discount > 0 && (
              <div>
                <span>Discount</span>
                <strong>{inr(card.money.discount)}</strong>
              </div>
            )}
            <div>
              <span>{words.delivery}</span>
              <strong>{inr(card.money.delivery_ex_gst)}</strong>
            </div>
            <div>
              <span>{words.gst}</span>
              <strong>{inr(card.money.cgst + card.money.sgst)}</strong>
            </div>
            <div className="grand">
              <span>{words.total}</span>
              <strong>{inr(card.money.total)}</strong>
            </div>
          </>
        )}
      </div>
      {card.kind === "blocked" && card.balance != null && card.limit != null && (
        <p className="quiet">
          {words.owes} {inr(card.balance)}. Limit {inr(card.limit)}.
        </p>
      )}
      {card.kind === "updated" && card.difference != null && (
        <p className="quiet">{words.sameOrder} {inr(card.difference)}.</p>
      )}
      {card.kind === "summary" && <p className="quiet">{words.waitYes}</p>}
      {card.kind === "quote" && <p className="quiet">{words.sayYes}</p>}
    </article>
  );
}
