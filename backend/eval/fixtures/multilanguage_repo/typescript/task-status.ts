export type TaskState = "queued" | "running" | "waiting_approval" | "testing" | "completed" | "failed";

export function statusFromWorkerEvent(event: { status: string }): TaskState {
  switch (event.status) {
    case "queued": return "queued";
    case "started": return "running";
    case "approval_required": return "waiting_approval";
    case "testing": return "testing";
    case "completed": return "completed";
    default: return "failed";
  }
}
