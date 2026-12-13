export type ChatLine = {
  role: "shop" | "warehouse";
  body: string;
  body_en?: string;
  at: string;
};

// Native words first, then the English in brackets when the language is not English.
export function withEnglish(text: string, english: string | undefined, language?: string) {
  const en = (english ?? "").trim();
  if (!en || language === "en" || en.toLowerCase() === text.trim().toLowerCase()) return text;
  return `${text} (${en})`;
}

export function ChatThread({ lines, shopLabel }: { lines: ChatLine[]; shopLabel: string }) {
  if (lines.length === 0) return null;
  return (
    <div className="thread" aria-label="Conversation">
      {lines.map((line, index) => (
        <p key={`${line.at}-${index}`} className={line.role === "shop" ? "bubble mine" : "bubble"}>
          <span className="who">{line.role === "shop" ? shopLabel : "Warehouse"}</span>
          {withEnglish(line.body, line.body_en)}
        </p>
      ))}
    </div>
  );
}
