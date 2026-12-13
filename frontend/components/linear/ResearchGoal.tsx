"use client";

import { useTranslations } from "next-intl";
import ExpandableText from "@/components/ExpandableText";

export default function ResearchGoal({ initialization, context }: { initialization: unknown; context: string }) {
  const t = useTranslations("researchGoal");
  const value = initialization && typeof initialization === "object" ? initialization as Record<string, unknown> : {};
  const brief = value.brief && typeof value.brief === "object" ? value.brief as Record<string, unknown> : {};
  const scope = brief.scope && typeof brief.scope === "object" ? brief.scope as Record<string, unknown> : {};
  if (typeof brief.question !== "string") return <ExpandableText text={context} maxLines={2} />;
  const text = (v: unknown) => typeof v === "string" && v ? v : t("notRecorded");
  return <section aria-label={t("title")} className="mt-3 space-y-3 text-sm" data-testid="research-goal">
    <h2 className="font-semibold text-slate-900 dark:text-white">{t("title")}</h2>
    <p className="whitespace-pre-wrap break-words text-base font-medium text-slate-900 dark:text-white">{brief.question}</p>
    <dl className="grid gap-x-4 gap-y-2 sm:grid-cols-[auto_minmax(0,1fr)] text-slate-600 dark:text-slate-300">
      <dt className="font-medium">{t("include")}</dt><dd className="whitespace-pre-wrap break-words">{text(scope.include)}</dd>
      <dt className="font-medium">{t("exclude")}</dt><dd className="whitespace-pre-wrap break-words">{typeof scope.exclude === "string" && !scope.exclude ? t("noneExcluded") : text(scope.exclude)}</dd>
      <dt className="font-medium">{t("dates")}</dt><dd>{text(brief.as_of)} → {text(brief.horizon)}</dd>
      <dt className="font-medium">{t("interval")}</dt><dd>{text(brief.step_scale)}</dd>
    </dl>
    <details className="text-slate-600 dark:text-slate-300">
      <summary className="cursor-pointer font-medium">{t("searchMethod")}</summary>
      <div className="mt-2 space-y-2"><p>{t("initialSearch")}</p><p>{t("watcherSearch")}</p></div>
    </details>
    <details className="text-slate-600 dark:text-slate-300">
      <summary className="cursor-pointer">{t("context")}</summary>
      <p className="mt-2 whitespace-pre-wrap break-words">{context}</p>
    </details>
  </section>;
}
