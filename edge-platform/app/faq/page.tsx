import type { Metadata } from "next";
import { getFaqs } from "@/lib/data";

// 정적 캐시(ISR): 60초마다 최신화 — 방문마다 서버 함수를 돌리지 않는다 (Vercel CPU 절약)
export const revalidate = 60;

// 관리자에서 등록/수정한 CMS 콘텐츠가 즉시 반영되도록 항상 최신 렌더

export const metadata: Metadata = {
  title: "자주 묻는 질문 (FAQ) — 실링팬·간접조명·센서조명",
  description: "실링팬 설치, 전기요금, 간접조명 밝기, 센서조명 제어 등 자주 묻는 질문과 답변.",
  alternates: { canonical: "/faq" },
};

export default async function FaqPage() {
  const faqs = await getFaqs();

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: faqs.map((f) => ({
      "@type": "Question",
      name: f.question,
      acceptedAnswer: { "@type": "Answer", text: f.answer },
    })),
  };

  return (
    <div className="mx-auto max-w-[760px] px-5 py-12 md:py-16">
      {faqs.length > 0 && (
        <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }} />
      )}
      <p className="kicker">FAQ</p>
      <h1 className="mt-3 text-2xl font-bold text-ink md:text-3xl">자주 묻는 질문</h1>

      {faqs.length > 0 ? (
        <div className="mt-8">
          {faqs.map((f) => (
            <details key={f.id} className="group border-b border-line">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-4 py-5 text-[16px] font-semibold text-ink">
                <span><span className="mr-2 font-bold text-gold">Q.</span>{f.question}</span>
                <span className="text-xl font-light text-gold transition-transform duration-200 group-open:rotate-45">+</span>
              </summary>
              <p className="prose pb-6">{f.answer}</p>
            </details>
          ))}
        </div>
      ) : (
        <div className="mt-10 rounded-2xl border border-dashed border-line bg-bg py-20 text-center text-[14px] text-muted">
          등록된 질문이 아직 없습니다.
        </div>
      )}
    </div>
  );
}
