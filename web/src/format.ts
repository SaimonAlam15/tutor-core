import { OUTCOMES, type ReviewOutcome } from "./types";

export function formatTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { dateStyle: "long" });
}

export function outcomeLabel(outcome: ReviewOutcome | null): string {
  return OUTCOMES.find((o) => o.value === outcome)?.label ?? "—";
}
