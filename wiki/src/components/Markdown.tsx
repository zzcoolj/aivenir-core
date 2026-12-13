import { isValidElement, useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import WikiFlowchart from "./WikiFlowchart";

const workflowTitles: Record<string,string> = {
  "linear/inputs": "Initialization workflow",
  "linear/first-step": "Linear reasoning workflow",
  "linear/watcher": "Watcher workflow",
};

const assets = import.meta.glob<string>("../../content/**/*.json", { eager: true, query: "?url", import: "default" });
let diagramSequence = 0;
let mermaidReady: Promise<typeof import("mermaid")["default"]> | undefined;

function Mermaid({ source }: { source: string }) {
  const [result, setResult] = useState({ svg: "", error: "" });
  useEffect(() => {
    let cancelled = false;
    const id = `wiki-mermaid-${++diagramSequence}`;
    async function render() {
      try {
        const mermaid = await (mermaidReady ??= import("mermaid").then(({ default: instance }) => {
          instance.initialize({ startOnLoad: false, securityLevel: "strict", theme: "default" });
          return instance;
        }));
        if (cancelled) return;
        const { svg } = await mermaid.render(id, source);
        if (!cancelled) setResult({ svg, error: "" });
      } catch (error) {
        console.error("Wiki diagram rendering failed", error);
        if (!cancelled) setResult({ svg: "", error: "The diagram could not render. See its source below." });
      }
    }
    void render();
    return () => { cancelled = true; };
  }, [source]);
  return <div className="mermaid-diagram" aria-label="Workflow diagram">
    {result.svg ? <div dangerouslySetInnerHTML={{ __html: result.svg }} /> : <p>{result.error || "Rendering the diagram..."}</p>}
    <details><summary>View source</summary><pre>{source}</pre></details>
  </div>;
}

function resolveLink(href: string, slug: string): { url?: string; sourcePath?: string } {
  if (/^(https?:|mailto:|#)/.test(href)) return { url: href };
  const path = new URL(href, `https://wiki.invalid/wiki/content/${slug}.md`).pathname;
  if (path.startsWith("/wiki/content/")) {
    const relative = path.slice("/wiki/content/".length);
    if (relative.endsWith(".md")) return { url: `#/${relative.slice(0, -3)}` };
    const asset = assets[`../../content/${relative}`];
    if (asset) return { url: asset };
  }
  const sourceURL = import.meta.env.VITE_AIVENIR_SOURCE_URL;
  return sourceURL ? { url: sourceURL.replace(/\/$/, "") + path } : { sourcePath: path.slice(1) };
}

export default function Markdown({ text, slug }: { text: string; slug: string }) {
  return <article className="wiki-prose"><ReactMarkdown remarkPlugins={[remarkGfm]} components={{
    a: ({ href, children }) => {
      const link = resolveLink(href || "", slug);
      return link.url ? <a href={link.url}>{children}</a> : <span>{children} <code>{link.sourcePath}</code></span>;
    },
    pre: ({ children }) => {
      if (isValidElement<{ className?: string; children?: string }>(children) && children.props.className === "language-mermaid") return workflowTitles[slug] ? <WikiFlowchart source={String(children.props.children).trim()} title={workflowTitles[slug]} readableByDefault /> : <Mermaid source={String(children.props.children).trim()} />;
      return <pre>{children}</pre>;
    },
  }}>{text}</ReactMarkdown></article>;
}
