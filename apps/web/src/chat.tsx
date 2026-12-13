export type ChatLine = {
  role: "shop" | "warehouse";
  body: string;
  at: string;
};

export function ChatThread({ lines, shopLabel }: { lines: ChatLine[]; shopLabel: string }) {
  if (lines.length === 0) return null;
  return (
    <div className="thread" aria-label="Conversation">
      {lines.map((line, index) => (
        <p key={`${line.at}-${index}`} className={line.role === "shop" ? "bubble mine" : "bubble"}>
          <span className="who">{line.role === "shop" ? shopLabel : "Warehouse"}</span>
          {line.body}
        </p>
      ))}
    </div>
  );
}
