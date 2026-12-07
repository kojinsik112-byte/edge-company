import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";

const URL = process.env.NEXT_PUBLIC_SUPABASE_URL || "";
const KEY = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "";

// Next.js 16: 'middleware' → 'proxy' 규약. 요청 전 Supabase 세션 토큰 갱신.
// 관리자 경로에서만 실행 — 공개 페이지까지 매 요청 Supabase 호출하면 Vercel CPU 한도 초과(2026-12-07 정지 사고).
export async function proxy(request: NextRequest) {
  let response = NextResponse.next({ request });
  if (!URL || !KEY) return response; // Supabase 미설정 시 통과

  const supabase = createServerClient(URL, KEY, {
    cookies: {
      getAll() {
        return request.cookies.getAll();
      },
      setAll(cookiesToSet) {
        cookiesToSet.forEach(({ name, value }) => request.cookies.set(name, value));
        response = NextResponse.next({ request });
        cookiesToSet.forEach(({ name, value, options }) =>
          response.cookies.set(name, value, options),
        );
      },
    },
  });

  await supabase.auth.getUser();
  return response;
}

export const config = {
  matcher: ["/admin/:path*"],
};
