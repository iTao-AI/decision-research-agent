import type {
  DiscoveryNode, EvidenceLocator, InterviewGroup, InterviewKit, WorldModel,
} from './discoveryTypes';

export function interviewRoleKey(role: string) {
  return role.normalize('NFKC').trim().replace(/\s+/g, ' ').toLowerCase();
}

function roleKey(group: InterviewGroup) {
  return interviewRoleKey(group.stakeholder_role);
}

function reserveIdentity(original: string, occupied: Set<string>) {
  let id = original;
  for (let suffix = 1; occupied.has(id); suffix++) {
    const ending = `-retained-${suffix}`;
    id = original.slice(0, 80 - ending.length) + ending;
  }
  occupied.add(id);
  return id;
}

export function mergeCandidateInterviewKit(
  confirmed: InterviewKit,
  candidate: InterviewKit,
  nodes: readonly DiscoveryNode[],
): InterviewKit {
  const nodeIds = new Set(nodes.map(({ id }) => id));
  const validTargets = (group: InterviewGroup) => group.target_node_ids.filter((id) => nodeIds.has(id));
  const previousById = new Map(confirmed.groups.map((group) => [group.id, group]));
  const candidateIds = new Set(candidate.groups.map(({ id }) => id));
  const exactMatches = new Set(candidate.groups.filter((group) => {
    const previous = previousById.get(group.id);
    return previous && roleKey(previous) === roleKey(group);
  }).map(({ id }) => id));
  const carried = new Set<string>();

  const groups = candidate.groups.map((group) => {
    const role = roleKey(group);
    const matchingRole = confirmed.groups.filter((previous) => roleKey(previous) === role);
    const uniqueRole = matchingRole.length === 1 &&
      !exactMatches.has(matchingRole[0].id) &&
      candidate.groups.filter((item) => roleKey(item) === role).length === 1;
    const previous = exactMatches.has(group.id)
      ? previousById.get(group.id)
      : uniqueRole ? matchingRole[0] : undefined;
    if (previous) carried.add(previous.id);

    return {
      ...group,
      target_node_ids: validTargets(group),
      completed: previous?.completed ?? false,
      linked_transcript_material_id: previous?.linked_transcript_material_id ?? null,
    };
  });
  const retainedGroups = confirmed.groups.filter(({ id }) => !carried.has(id));
  if (groups.length + retainedGroups.length > 12) {
    throw new Error('合稿超过 12 组访谈，当前确认版及访谈进度仍保留。');
  }

  // Preserve the historical role and its questions when model IDs are reused.
  const questionIds = new Set(groups.flatMap((group) => group.questions.map(({ id }) => id)));
  for (const group of retainedGroups) {
    groups.push({
      ...group,
      id: reserveIdentity(group.id, candidateIds),
      target_node_ids: validTargets(group),
      questions: group.questions.map((question) => ({
        ...question,
        id: reserveIdentity(question.id, questionIds),
      })),
    });
  }
  return { groups };
}

export function discoveryBundleLocators(world: WorldModel, kit: InterviewKit): EvidenceLocator[] {
  const questions = kit.groups.flatMap((group) => group.questions);
  const citations = [...world.nodes, ...world.entities, ...world.edges, ...world.hypotheses, ...questions]
    .flatMap((item) => item.citations);
  return [...new Map(citations.map((citation) => [
    JSON.stringify([citation.material_id, citation.anchor]), citation,
  ])).values()];
}
