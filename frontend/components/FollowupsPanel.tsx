"use client";
// Real-mode follow-up approval queue. Sending is possible only after
// approval; the backend enforces the gate, provider config (503 when
// unconfigured), recipient validation, and idempotency.
import { useState } from "react";
import { fetchJson, type Followup } from "../services/api";

export default function FollowupsPanel({ followups, actor, onChange }: {
  followups: Followup[]; actor: string; onChange: () => Promise<void>;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  async function act(id: string, action: "approve" | "send") {
    setBusy(id + action); setError("");
    try {
      await fetchJson(`/followups/${id}/${action}`, {
        method: "POST",
        body: action === "approve" ? JSON.stringify({ approved_by: actor }) : undefined,
      });
      await onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Follow-up action failed.");
    } finally { setBusy(""); }
  }
  return (
    <section className="mt-8">
      <h2 className="text-xl font-semibold">Follow-up emails</h2>
      <p className="text-sm text-slate-600">
        Drafts send only after approval. If email is not configured on the
        server, sending explains what to set instead of pretending to send.
      </p>
      {error && <p className="mt-2 text-sm text-red-700">{error}</p>}
      {followups.length === 0 && <p className="mt-2 text-sm">No follow-up drafts yet.</p>}
      <ul className="mt-3 space-y-3">
        {followups.map((f) => (
          <li key={f.id} className="rounded border p-3">
            <p className="font-medium">{f.subject}</p>
            <p className="text-sm text-slate-600">To {f.to} · status: {f.status}
              {f.status === "sent" && f.send_provider &&
                ` via ${f.send_provider}${f.provider_message_id ? ` (id ${f.provider_message_id})` : ""}`}
            </p>
            {f.status === "failed" && f.send_error &&
              <p className="text-sm text-red-700">{f.send_error}</p>}
            <div className="mt-2 flex gap-2">
              {f.status === "draft" && (
                <button className="rounded bg-slate-900 px-3 py-1 text-white disabled:opacity-50"
                  disabled={busy !== ""} onClick={() => act(f.id, "approve")}>Approve</button>)}
              {(f.status === "approved" || f.status === "failed") && (
                <button className="rounded bg-emerald-700 px-3 py-1 text-white disabled:opacity-50"
                  disabled={busy !== ""} onClick={() => act(f.id, "send")}>
                  {f.status === "failed" ? "Retry send" : "Send email"}</button>)}
            </div>
          </li>))}
      </ul>
    </section>
  );
}
