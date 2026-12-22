import { legalMarkdown, renderLegal, type LegalDoc } from "@/lib/legal";

export function LegalPage({ doc, appendix }: { doc: LegalDoc; appendix?: LegalDoc }) {
  return (
    <main className="legal">
      <article dangerouslySetInnerHTML={{ __html: renderLegal(legalMarkdown(doc)) }} />
      {appendix && (
        <section id="retention-periods" dangerouslySetInnerHTML={{ __html: renderLegal(legalMarkdown(appendix)) }} />
      )}
    </main>
  );
}
