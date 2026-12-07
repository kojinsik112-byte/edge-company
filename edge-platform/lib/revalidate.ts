"use server";
import { revalidatePath } from "next/cache";

/** 관리자 저장 직후 공개 페이지 캐시를 즉시 갱신 */
export async function revalidateSite() {
  revalidatePath("/", "layout");
}
