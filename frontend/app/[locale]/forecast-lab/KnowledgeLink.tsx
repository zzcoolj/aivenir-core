"use client";

/** Open the saved knowledge entry, without fetching or changing experiment data. */
export default function KnowledgeLink({ id }: { id: string }) {
  return <a href={`#fact-${id}`} className="inline-block rounded px-1 font-medium text-blue-700 underline underline-offset-2 focus-visible:outline-2 dark:text-blue-300"
    aria-label={`View knowledge ${id} Original language and source`}
    onClick={event => {
      const entry = document.getElementById(`fact-${id}`);
      if (!(entry instanceof HTMLDetailsElement)) return;
      event.preventDefault();
      entry.open = true;
      entry.querySelector("summary")?.focus({ preventScroll: true });
      entry.scrollIntoView({ block: "center", behavior: "instant" });
    }}>{id}</a>;
}
