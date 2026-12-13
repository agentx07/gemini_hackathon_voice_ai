import { useEffect, useState, type FormEvent } from "react";

type Step = "details" | "code" | "verified";

const EMPTY = {
  display_name: "",
  username: "",
  password: "",
  email: "",
  shop_name: "",
  gstin: "",
  street: "",
  state: "",
  area: "",
};

export function SignupPanel({ onDone, onCancel }: { onDone: (username: string) => void; onCancel: () => void }) {
  const [form, setForm] = useState(EMPTY);
  const [states, setStates] = useState<string[]>([]);
  const [gstExamples, setGstExamples] = useState<Record<string, string>>({});
  const [areas, setAreas] = useState<string[]>([]);
  const [step, setStep] = useState<Step>("details");
  const [pendingId, setPendingId] = useState("");
  const [code, setCode] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetch("/v1/states")
      .then((response) => (response.ok ? response.json() : null))
      .then((body) => {
        if (body?.states) setStates(body.states);
        if (body?.gstin_examples) setGstExamples(body.gstin_examples);
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    const query = form.area.trim();
    if (!form.state || query.length < 2) {
      setAreas([]);
      return;
    }
    const timer = window.setTimeout(() => {
      const params = new URLSearchParams({ state: form.state, q: query });
      fetch(`/v1/places?${params}`)
        .then((response) => (response.ok ? response.json() : null))
        .then((body) => setAreas(body?.areas ?? []))
        .catch(() => setAreas([]));
    }, 300);
    return () => window.clearTimeout(timer);
  }, [form.area, form.state]);

  function setField(key: keyof typeof EMPTY, value: string) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function submitDetails(event: FormEvent) {
    event.preventDefault();
    setNotice("");
    setBusy(true);
    const response = await fetch("/v1/signup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(form),
    });
    setBusy(false);
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      setNotice(body.detail || "The shop could not be started.");
      return;
    }
    setPendingId(body.pending_id);
    setCode("");
    setStep("code");
  }

  async function submitCode(event: FormEvent) {
    event.preventDefault();
    setNotice("");
    setBusy(true);
    const response = await fetch("/v1/signup/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pending_id: pendingId, code }),
    });
    setBusy(false);
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      setNotice(body.detail || "That code is not right.");
      return;
    }
    setStep("verified");
  }

  if (step === "verified") {
    return (
      <section className="verified-card">
        <span className="verified-mark" aria-hidden="true">✓</span>
        <h2>Verified</h2>
        <p>Your shop is ready.</p>
        <button className="hold" type="button" onClick={() => onDone(form.username)}>
          Log in
        </button>
      </section>
    );
  }

  if (step === "code") {
    return (
      <form className="code-form" onSubmit={submitCode}>
        <p className="sent">Enter the OTP sent successfully.</p>
        <input
          value={code}
          onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))}
          aria-label="Verification code"
          placeholder="6-digit code"
          inputMode="numeric"
          autoComplete="one-time-code"
        />
        <button className="hold" type="submit" disabled={busy}>
          Verify
        </button>
        <button
          className="text-link"
          type="button"
          onClick={() => {
            setStep("details");
            setNotice("");
          }}
        >
          Start again
        </button>
        {notice && <p className="notice">{notice}</p>}
      </form>
    );
  }

  return (
    <form className="code-form" onSubmit={submitDetails}>
      <input value={form.display_name} onChange={(event) => setField("display_name", event.target.value)} aria-label="Your name" placeholder="Your name" autoComplete="name" />
      <input value={form.username} onChange={(event) => setField("username", event.target.value.toLowerCase())} aria-label="Username" placeholder="Username" autoCapitalize="none" autoComplete="username" />
      <div className="field-block">
        <input value={form.password} onChange={(event) => setField("password", event.target.value)} aria-label="Password" placeholder="Password" type="password" autoComplete="new-password" />
        <span className="field-hint">Enter 8 or more characters</span>
      </div>
      <input value={form.email} onChange={(event) => setField("email", event.target.value)} aria-label="Email" placeholder="Email" autoCapitalize="none" autoComplete="email" />
      <input value={form.shop_name} onChange={(event) => setField("shop_name", event.target.value)} aria-label="Shop name" placeholder="Shop name" />
      <div className="field-block">
        <input
          value={form.gstin}
          onChange={(event) => setField("gstin", event.target.value.toUpperCase())}
          aria-label="GSTIN"
          placeholder={form.state && gstExamples[form.state] ? gstExamples[form.state] : "GSTIN"}
          autoCapitalize="characters"
        />
        {form.state && gstExamples[form.state] && (
          <span className="field-hint">Example for {form.state}. Replace it with the shop GSTIN.</span>
        )}
      </div>
      <input value={form.street} onChange={(event) => setField("street", event.target.value)} aria-label="Street" placeholder="Street" autoComplete="street-address" />
      <input value="India" aria-label="Country" readOnly />
      <select aria-label="State" value={form.state} onChange={(event) => setField("state", event.target.value)}>
        <option value="">State</option>
        {states.map((name) => (
          <option key={name} value={name}>
            {name}
          </option>
        ))}
      </select>
      <input value={form.area} onChange={(event) => setField("area", event.target.value)} aria-label="Area" placeholder="Area in the state" />
      {areas.length > 0 && (
        <div className="areas">
          {areas.map((label) => (
            <button key={label} type="button" onClick={() => setField("area", label)}>
              {label}
            </button>
          ))}
        </div>
      )}
      <button className="hold" type="submit" disabled={busy}>
        Create shop
      </button>
      <button className="text-link" type="button" onClick={onCancel}>
        Back
      </button>
      {notice && <p className="notice">{notice}</p>}
    </form>
  );
}
