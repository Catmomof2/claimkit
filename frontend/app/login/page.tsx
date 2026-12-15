"use client";
import { useState } from "react";
import { REAL_DATA_MODE, supabase } from "../../services/supabase";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  if (!REAL_DATA_MODE) {
    return <main className="mx-auto max-w-3xl p-6">
      <h1 className="text-3xl font-bold">Sign in</h1>
      <p className="mt-2">This deployment is running the labelled sample demo;
        sign-in is enabled when real-data mode is configured.</p>
    </main>;
  }
  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const { error } = await supabase().auth.signInWithPassword({ email, password });
    if (error) setMessage(error.message);
    else window.location.href = "/dashboard";
  }
  return (
    <main className="mx-auto max-w-md p-6">
      <h1 className="text-3xl font-bold">Sign in to ClaimKit</h1>
      <form onSubmit={onSubmit} className="mt-4 grid gap-3">
        <label className="text-sm">Email
          <input required type="email" className="w-full rounded border p-2"
            value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="text-sm">Password
          <input required type="password" className="w-full rounded border p-2"
            value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <button className="rounded bg-slate-900 px-4 py-2 text-white" type="submit">Sign in</button>
        {message && <p className="text-sm text-red-700">{message}</p>}
      </form>
    </main>
  );
}
