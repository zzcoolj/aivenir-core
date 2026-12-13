import { useEffect, useState } from "react";
import Markdown from "./components/Markdown";
import InitializationExample, { type Recording } from "./components/InitializationExample";
import ReasoningExample, { type ReasoningRecording } from "./components/ReasoningExample";
import WatcherExample, { type WatcherRecording } from "./components/WatcherExample";
import watcherRecordingURL from "../content/linear/examples/watcher-example.json?url";
import reasoningRecording from "../content/linear/examples/reasoning-example.json";
import recording from "../content/linear/examples/initialization-example.json";

const documents = import.meta.glob<string>("../content/**/*.md", { eager: true, query: "?raw", import: "default" });
type NavPage={path:string;title:string;children?:NavPage[]};
const sections:{title:string;pages:NavPage[]}[] = [
  { title: "Start here", pages: [{path:"index",title:"Wiki home"}] },
  { title: "Linear reasoning", pages: [
    {path:"linear/design-principles",title:"Design and data",children:[{path:"linear/forecast-lab",title:"Forecast Lab"}]},
    {path:"linear/settings",title:"Settings"},
    {path:"linear/inputs",title:"Initialization",children:[{path:"linear/initialization-example",title:"Replay"}]},
    {path:"linear/first-step",title:"Linear reasoning",children:[{path:"linear/reasoning-example",title:"First-round replay"}]},
    {path:"linear/watcher",title:"Watcher",children:[{path:"linear/watcher-example",title:"Offline replay"}]},
  ] },
  { title: "End-state-first", pages: [{path:"end-state-first/inputs",title:"Input and output"},{path:"end-state-first/guide",title:"User guide"}] },
];
function currentPage() { return window.location.hash.slice(2).split("#")[0] || "index"; }
const diagram = documents["../content/linear/inputs.md"].match(/```mermaid\s*\n([\s\S]*?)```/)?.[1] || "";
const reasoningDiagram = documents["../content/linear/first-step.md"].match(/```mermaid\s*\n([\s\S]*?)```/)?.[1] || "";
const watcherDiagram = documents["../content/linear/watcher.md"].match(/```mermaid\s*\n([\s\S]*?)```/)?.[1] || "";
if (!diagram) throw new Error("Initialization Wiki flowchart is missing");

export default function App() {
  const [slug, setSlug] = useState(currentPage);
  const [watcherRecording,setWatcherRecording]=useState<WatcherRecording|null>(null);
  const [watcherError,setWatcherError]=useState("");
  useEffect(()=>{
    if(slug!=="linear/watcher-example"||watcherRecording)return;
    const controller=new AbortController();
    fetch(watcherRecordingURL,{signal:controller.signal}).then(response=>{if(!response.ok)throw new Error("Recording failed to load");return response.json();})
      .then(setWatcherRecording).catch(error=>{if(error.name!=="AbortError")setWatcherError("The recording could not load. Refresh to try again.");});
    return ()=>controller.abort();
  },[slug,watcherRecording]);
  useEffect(() => {
    function change() { setSlug(currentPage()); window.scrollTo(0, 0); }
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  const text = documents[`../content/${slug}.md`];
  const parent=sections.flatMap(section=>section.pages).find(page=>page.children?.some(child=>child.path===slug));
  return <div className="wiki-shell">
    <aside className="wiki-sidebar"><a className="wiki-brand" href="#/">Aivenir Wiki</a><p>Design, inputs, and workflows</p>
      {import.meta.env.BASE_URL === "/wiki/" && <a className="wiki-back-link" href="/">Aivenir website</a>}
      {import.meta.env.VITE_AIVENIR_SOURCE_URL && <a className="wiki-back-link" href={import.meta.env.VITE_AIVENIR_SOURCE_URL.replace("/blob/", "/tree/")}>Source code</a>}
      <nav aria-label="Wiki navigation">{sections.map(section => <section key={section.title}><h2>{section.title}</h2><ul className="wiki-page-list">{section.pages.map(page=><li key={page.path}><a href={`#/${page.path}`} aria-current={slug===page.path?"page":undefined}>{page.title}</a>{page.children&&<ul className="wiki-child-pages" aria-label={`${page.title} replay`}>{page.children.map(child=><li key={child.path}><a href={`#/${child.path}`} aria-current={slug===child.path?"page":undefined}>{child.title}</a></li>)}</ul>}</li>)}</ul></section>)}</nav>
    </aside>
    <main className="wiki-main">
      {parent&&<a className="wiki-back-link" href={`#/${parent.path}`}>← Back to {parent.title}</a>}
      {!text ? <><h1>Page not found</h1><a href="#/">Return to Wiki home</a></> : slug === "linear/initialization-example" ? <>
        <InitializationExample diagram={diagram} recording={recording as Recording} />
        <details className="example-notes"><summary>About this replay</summary><Markdown text={text} slug={slug} /></details>
      </> : slug === "linear/reasoning-example" ? <>
        <ReasoningExample diagram={reasoningDiagram} recording={reasoningRecording as ReasoningRecording} />
        <details className="example-notes"><summary>About this replay</summary><Markdown text={text} slug={slug} /></details>
      </> : slug === "linear/watcher-example" ? <>
        {watcherRecording ? <WatcherExample diagram={watcherDiagram} recording={watcherRecording} /> : <p>{watcherError||"Loading the recording..."}</p>}
        <details className="example-notes"><summary>About this replay</summary><Markdown text={text} slug={slug} /></details>
      </> : <Markdown key={slug} text={text} slug={slug} />}
    </main>
  </div>;
}
