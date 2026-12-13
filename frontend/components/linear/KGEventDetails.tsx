"use client";
import { useTranslations } from "next-intl";

export default function KGEventDetails({ metadata }: { metadata: Record<string, unknown> }) {
  const t = useTranslations("kgReasoning");
  const sections = ["conditions", "assumptions", "facts", "gaps"] as const;
  const values = {
    conditions: metadata.conditions,
    assumptions: metadata.assumptions,
    facts: metadata.fact_ids,
    gaps: Array.isArray(metadata.uncertainties) ? metadata.uncertainties.map(g =>
      g && typeof g === "object" && "question" in g ? String(g.question) : "") : [],
  };
  const validation = metadata.watcher_validation as { outcome?: string } | undefined;
  const pairs = Array.isArray(metadata.coexistence) ? metadata.coexistence : [];
  return <div className="space-y-3 text-xs" data-testid="kg-event-details">
    {metadata.window_start && metadata.window_end ? <p><span className="font-semibold">{t("window")}: </span>{String(metadata.window_start)} – {String(metadata.window_end)}</p> : metadata.window_start === null && metadata.window_end === null ? <p>{t("unknownTime")}</p> : null}
    {typeof metadata.next_check_date === "string" && <p>{t("nextCheck")}: {String(metadata.next_check_date)}</p>}
    {typeof metadata.last_checked_date === "string" && <p>{t("lastChecked")}: {String(metadata.last_checked_date)}</p>}
    {validation?.outcome && ["confirmed", "modified", "rejected", "unknown"].includes(validation.outcome) && <p>{t("lastValidation")}: {t(`outcomes.${validation.outcome}`)}</p>}
    {sections.map(key => Array.isArray(values[key]) && values[key].length > 0 && <div key={key}>
      <p className="font-semibold">{t(key)}</p>
      <ul className="list-disc space-y-1 pl-4">{values[key].map((value, i) => <li key={i}>{String(value)}</li>)}</ul>
    </div>)}
    {pairs.length > 0 && <div><p className="font-semibold">{t("coexistence")}</p>
      {pairs.map((pair, i) => {
        const p = pair as Record<string, unknown>;
        const relation = p.relation === "can_cooccur" || p.relation === "mutually_exclusive" ? p.relation : "unknown";
        return <p key={i}>{t(relation)}：{String(p.reason ?? "")}</p>;
      })}
    </div>}
  </div>;
}
