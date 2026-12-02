const associationPattern = /^[A-Za-z0-9_-]{1,128}$/;

export function requestedAssociation(direction: "research" | "fieldwork") {
  const params = new URLSearchParams(window.location.search);
  const id = params.get(direction === "research" ? "fieldworkResearch" : "research");
  return id && associationPattern.test(id) ? id : undefined;
}

export function supplementalResearchAddress(id: string, findingId?: string) {
  const params = new URLSearchParams({ fieldworkResearch: id });
  if (findingId) params.set("finding", findingId);
  return `/?${params}`;
}

export function returnToResearchAction(id: string) {
  return `/fieldwork?${new URLSearchParams({ research: id })}`;
}
