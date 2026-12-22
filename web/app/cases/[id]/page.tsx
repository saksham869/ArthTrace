import CaseView from "@/components/cases/CaseView";

export default async function CasePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <CaseView key={id} caseId={id} />;
}
