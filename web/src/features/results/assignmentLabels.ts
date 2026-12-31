type AssignmentIdentity = { assignment_id: string; title: string; title_context?: string };

export function assignmentTitle(assignment: Pick<AssignmentIdentity, "title">): string {
  return assignment.title.trim() || "제목 없는 과제";
}

// Older portals sent an opaque key as a disambiguator. Keep it out of visible
// and accessible labels, even when only a single receipt is in the response.
// This presentation-only marker is never sent back as an assignment number.
function legacyMarker(id: string): string {
  let value = 0x811c9dc5;
  for (const c of id) value = Math.imul(value ^ c.charCodeAt(0), 0x01000193);
  return "구분 " + (value >>> 0).toString(36).toUpperCase().padStart(7, "0");
}

/** Put the stable course number first, where a narrow select can show it. */
export function assignmentLabel(item: AssignmentIdentity) {
  const title = assignmentTitle(item);
  const context = item.title_context?.trim() || "";
  const legacy = /(?:^|\s*·\s*)과제 구분\s+/.exec(context);
  const numbered = /^((?:과제|Git) \d{2,})(?: · (.+))?$/.exec(context);
  const prefix = legacy ? legacyMarker(item.assignment_id) : numbered?.[1];
  const detail = legacy ? context.slice(0, legacy.index).trim() : numbered ? numbered[2] || "" : context;
  const heading = prefix ? `${prefix} · ${title}` : title;
  return {heading, detail, label: detail ? `${heading} · ${detail}` : heading};
}

// Use the complete course assignment list, not the current page of students.
// IDs keep equal titles distinct without leaking generated keys into labels.
export function assignmentLabels(assignments: AssignmentIdentity[]): Map<string, string> {
  const groups = new Map<string, Set<string>>();
  const contexts = new Map<string, string>();
  for (const assignment of assignments) {
    const title = assignmentTitle(assignment);
    if (!groups.has(title)) groups.set(title, new Set());
    groups.get(title)!.add(assignment.assignment_id);
    if (assignment.title_context) contexts.set(assignment.assignment_id, assignmentLabel(assignment).label);
  }
  const labels = new Map<string, string>();
  for (const [title, ids] of groups) {
    [...ids].sort().forEach((id, index) => labels.set(id,
      contexts.get(id) ?? (ids.size > 1 ? `동명 과제 ${index + 1} · ${title}` : title)));
  }
  return labels;
}
