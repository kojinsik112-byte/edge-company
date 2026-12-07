"use client";

import { createBrowserClient } from "@supabase/ssr";
import { SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_READY } from "./env";

// 브라우저(클라이언트 컴포넌트)용 Supabase 클라이언트
// env 미설정(로컬 빌드·프리렌더) 시 던지지 않고 '항상 실패하는' 자리표시 클라이언트를 돌려준다.
export function createClient() {
  if (!SUPABASE_READY) {
    const fail = { data: null, error: { message: "Supabase 미설정" } };
    const chain: Record<string, unknown> = {};
    const self = () => chain;
    ["from", "select", "insert", "update", "delete", "eq", "neq", "order", "limit", "range", "contains", "ilike", "maybeSingle", "single", "upload", "remove", "getPublicUrl", "storage"].forEach((k) => (chain[k] = self));
    chain.then = (res: (v: unknown) => void) => res(fail);
    chain.auth = { getUser: async () => ({ data: { user: null }, error: null }), signInWithPassword: async () => fail, signOut: async () => ({ error: null }) };
    return chain as unknown as ReturnType<typeof createBrowserClient>;
  }
  return createBrowserClient(SUPABASE_URL, SUPABASE_ANON_KEY);
}
