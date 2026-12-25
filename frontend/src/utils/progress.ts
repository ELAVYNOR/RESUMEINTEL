import type { RunEvent } from "../services/runs";

const RANK = { queued: 0, active: 1, done: 2, failed: 2, cancelled: 2 } as const;

const keyOf = (event: RunEvent) => event.task_id ?? `${event.stage}:${event.revision}`;

/** Merge task events without letting duplicates, stale runs, or late updates regress state. */
export function mergeEvents(rows: RunEvent[], fresh: RunEvent[], runId: string): RunEvent[] {
  const byKey = new Map(rows.map((event) => [keyOf(event), event]));
  for (const event of fresh) {
    if (event.run_id !== runId) continue;
    const old = byKey.get(keyOf(event));
    const attempt = event.attempt ?? 1;
    const before = old?.attempt ?? 1;
    const newer =
      !old ||
      attempt > before ||
      (attempt === before &&
        (RANK[event.state] > RANK[old.state] ||
          (RANK[event.state] === RANK[old.state] &&
            RANK[old.state] < 2 &&
            event.sequence > old.sequence)));
    if (newer) byKey.set(keyOf(event), event);
  }
  return Array.from(byKey.values());
}
