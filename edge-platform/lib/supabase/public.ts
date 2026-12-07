import { createClient as createSupabaseClient } from "@supabase/supabase-js";
import { SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_READY } from "./env";

/**
 * 공개 페이지용 Supabase 클라이언트 (쿠키·세션 없음).
 * 쿠키를 읽지 않으므로 페이지가 정적 캐시(ISR)로 렌더될 수 있다.
 * RLS 가 published=true 만 허용하므로 비공개 행은 자동으로 제외된다.
 */
export function createPublicClient() {
  if (!SUPABASE_READY) return null;
  return createSupabaseClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
  });
}
