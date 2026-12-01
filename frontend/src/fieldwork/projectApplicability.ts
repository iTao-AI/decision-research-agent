import type { Area, Project } from "./fieldworkClient";

export type ReviewReason = "replaced" | "proposal" | "new-material";

export function affectedAreas(project: Project) {
  const result = new Map<Area, ReviewReason>();
  const retired = new Set(project.materials.filter((material) => !material.active).map((material) => material.id));
  const replacedEvidence = new Set(project.confirmed.evidence.filter((entry) => retired.has(entry.material_id)).map((entry) => entry.id));
  const interviewEvidence = project.confirmed.evidence.find((entry) =>
    entry.material_id === "seed_interview" && entry.producer_run_id === "seed");
  const candidate = project.proposal;
  const letterIndex = project.materials.findIndex((material) => material.id === project.confirmed.correspondence_id);
  const pairedMaterials = project.materials.filter((material) =>
    [project.confirmed.correspondence_id, project.confirmed.work_order_id].includes(material.id));
  const hasNewMaterial = project.confirmed.case_review && letterIndex > 0 &&
    project.materials.slice(0, letterIndex).some((material) =>
      material.active && !pairedMaterials.some((selected) => material.sha256 === selected.sha256));
  const newEvidence = new Set(candidate?.status === "pending"
    && project.materials.some((material) => material.active && material.id === candidate.material_id)
    && !project.confirmed.evidence.some((entry) => entry.material_id === candidate.material_id)
    ? candidate.evidence.filter((entry) => entry.material_id === candidate.material_id).map((entry) => entry.id)
    : []);
  const compare = (text: string) => text.normalize("NFKC").replace(/[\s。!?;]|(?<![0-9]),|,(?![0-9])/gu, "");

  for (const confirmed of project.confirmed.items) {
    // An independently supported interview can continue after a letter is replaced.
    const independentInterview = confirmed.area === "interview" && confirmed.state === "proceed" &&
      interviewEvidence && confirmed.evidence_ids.includes(interviewEvidence.id);
    if (!independentInterview && confirmed.evidence_ids.some((id) => replacedEvidence.has(id))) {
      result.set(confirmed.area, "replaced");
      continue;
    }
    if (confirmed.area === "demo" && hasNewMaterial) {
      result.set(confirmed.area, "new-material");
      continue;
    }
    if (confirmed.area === "interview" || newEvidence.size === 0) continue;
    const proposed = candidate?.items.find((item) => item.area === confirmed.area);
    // Only flag an observed change backed by the new material. Keep both decisions intact.
    if (proposed?.evidence_ids.some((id) => newEvidence.has(id)) &&
      (proposed.state !== confirmed.state || (confirmed.state === "proceed" &&
        (["action", "reason", "question"] as const).some((field) =>
          compare(proposed[field]) !== compare(confirmed[field]))))) {
      result.set(confirmed.area, "proposal");
    }
  }
  return result;
}
