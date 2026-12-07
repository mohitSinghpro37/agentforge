import { cn } from "@/lib/utils";

/** Pre-formatted text block for model output, logs and file contents. Content is rendered as text, never as HTML. */
export function Pre({ children, className, maxHeight = "28rem" }: { children: string | null | undefined; className?: string; maxHeight?: string }) {
  return (
    <pre className={cn("overflow-auto whitespace-pre-wrap break-words rounded-md border bg-muted/40 p-3 text-xs leading-relaxed", className)} style={{ maxHeight }}>
      {children || "—"}
    </pre>
  );
}

export function JsonView({ value, className }: { value: unknown; className?: string }) {
  return <Pre className={className}>{JSON.stringify(value, null, 2)}</Pre>;
}

/** Minimal markdown-ish renderer: headings, bullets, code fences, paragraphs. Safe: builds React nodes, no innerHTML. */
export function Prose({ text, className }: { text: string | null | undefined; className?: string }) {
  if (!text) return <p className="text-sm text-muted-foreground">—</p>;
  const blocks: JSX.Element[] = [];
  const lines = text.split("\n");
  let i = 0;
  let key = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.startsWith("```")) {
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].startsWith("```")) code.push(lines[i++]);
      i++;
      blocks.push(<Pre key={key++} maxHeight="20rem">{code.join("\n")}</Pre>);
      continue;
    }
    const h = /^(#{1,4})\s+(.*)$/.exec(line);
    if (h) {
      const size = ["text-lg", "text-base", "text-sm", "text-sm"][h[1].length - 1];
      blocks.push(<p key={key++} className={cn("mt-3 font-semibold", size)}>{h[2]}</p>);
      i++;
      continue;
    }
    if (/^\s*[-*]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*[-*]\s+/, ""));
      blocks.push(
        <ul key={key++} className="ml-5 list-disc space-y-0.5">
          {items.map((it, j) => <li key={j}>{it}</li>)}
        </ul>,
      );
      continue;
    }
    if (line.trim()) blocks.push(<p key={key++}>{line}</p>);
    i++;
  }
  return <div className={cn("space-y-1.5 text-sm leading-relaxed", className)}>{blocks}</div>;
}
