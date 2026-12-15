// Supabase client for real-data mode. Configured only when both public
// env vars are set; otherwise the app stays in labelled sample-demo mode.
import { createClient, type SupabaseClient } from "@supabase/supabase-js";

export const SUPABASE_URL = process.env.NEXT_PUBLIC_SUPABASE_URL ?? "";
export const SUPABASE_ANON_KEY = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? "";
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "";

/** Real-data mode needs the API and Supabase auth both configured. */
export const REAL_DATA_MODE = Boolean(API_URL && SUPABASE_URL && SUPABASE_ANON_KEY);

let client: SupabaseClient | null = null;
export function supabase(): SupabaseClient {
  if (!REAL_DATA_MODE) throw new Error("Supabase is not configured (demo mode).");
  client ??= createClient(SUPABASE_URL, SUPABASE_ANON_KEY);
  return client;
}

export async function accessToken(): Promise<string | null> {
  if (!REAL_DATA_MODE) return null;
  const { data } = await supabase().auth.getSession();
  return data.session?.access_token ?? null;
}
