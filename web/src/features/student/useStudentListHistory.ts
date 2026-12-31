import {useEffect, useMemo, useState} from "react";

type Entry = {scope: string; page: string; option: string; queryId?: string; sealedQuery?: string; expanded?: boolean; pageNumber?: number};
const tabSearches = new Map<string, string>();
const returnTasks = new Map<string, {scope: string; page: string; course: string; assignment: string}>();
export function clearStudentSearches() {
  tabSearches.clear();
  returnTasks.clear();
}
export const maxSearchLength = 200;

function read(scope: string | undefined, page: string): Entry | undefined {
  const entry = typeof window !== "undefined" && window.history.state?.autogradeStudentList;
  return scope && entry?.scope === scope && entry.page === page ? entry : undefined;
}

function write(entry: Entry) {
  try {
    window.history.replaceState({...window.history.state, autogradeStudentList: entry}, "");
  } catch {
    // Browsers may limit history writes. The live controls still work.
  }
}

const encode = (bytes: Uint8Array) => btoa(String.fromCharCode(...bytes));

// Only non-authorizing visit metadata belongs in history. Older servers may
// omit navigation_scope; use a random document-local marker in that case.
export function newVisitScope() {
  return encode(crypto.getRandomValues(new Uint8Array(16)));
}

export function studentVisit(scope?: string) {
  return scope ? {autogradeStudentScope: scope} : null;
}

export function markStudentVisit(scope: string) {
  if (window.history.state?.autogradeStudentScope === scope) return;
  try {
    window.history.replaceState({...window.history.state, ...studentVisit(scope)}, "");
  } catch {
    // A browser history quota must not interrupt an authenticated session.
  }
}

// Keep task identities in this document only. A history entry carries an
// opaque bookmark, which cannot navigate, open a task or trigger a request.
export function rememberTask(scope: string | undefined, page: string, course: string, assignment: string) {
  if (!scope) return;
  try {
    const id = encode(crypto.getRandomValues(new Uint8Array(12)));
    window.history.replaceState({...window.history.state, autogradeStudentReturn: id}, "");
    if (returnTasks.size >= 64) returnTasks.delete(returnTasks.keys().next().value!);
    returnTasks.set(id, {scope, page, course, assignment});
  } catch { /* Navigation must still work when history writes are restricted. */ }
}

export function returningTask(scope: string | undefined, page: string) {
  const task = returnTasks.get(window.history.state?.autogradeStudentReturn);
  return scope && task?.scope === scope && task.page === page ? task : undefined;
}

// Unlike Home and Materials, the course list lives in the long-running
// portal. Keep its selection local to this visit, including without history.
const taskChoices = ["all", "open", "pending", "awaiting_publication", "attention", "completed"];
export function useCourseTaskFilter(scope: string | undefined, course: string, visit: number) {
  const page = "course/" + course;
  const [live, setLive] = useState<{scope?: string; page: string; visit: number; option: string}>();
  // Report overlays and in-page anchors can change history.state without a
  // portal visit. They must not change the filter or unmount an open editor.
  const initial = useMemo(() => read(scope, page), [scope, page, visit]);
  const saved = live?.visit === visit && live.scope === scope && live.page === page ? live : initial;
  const option = course && saved && taskChoices.includes(saved.option) ? saved.option : "all";
  function choose(value: string) {
    if (!course || !taskChoices.includes(value)) return;
    setLive({scope, page, visit, option: value});
    if (scope) write({scope, page, option: value});
  }
  return [option, choose] as const;
}

function validPage(value = 1) {
  return Number.isSafeInteger(value) && value >= 1 && value <= 999_999_999 ? value : 1;
}
const decode = (value: string) => Uint8Array.from(atob(value), c => c.charCodeAt(0));
const cacheKey = (entry: Entry) => JSON.stringify([entry.scope, entry.page, entry.queryId]);
const algorithm = (entry: Entry) => ({
  name: "AES-GCM", iv: decode(entry.queryId!), additionalData: new TextEncoder().encode(cacheKey(entry)),
});

async function searchKey(csrf: string) {
  const material = new TextEncoder().encode("autograde-material-search\0" + csrf);
  const digest = await crypto.subtle.digest("SHA-256", material);
  return crypto.subtle.importKey("raw", digest, "AES-GCM", false, ["encrypt", "decrypt"]);
}

// The parent remounts these controls on navigation or session change. Only
// non-credential navigation metadata is saved in clear.
export function useStudentListHistory<T extends string>(scope: string | undefined, page: string, choices: readonly T[], {csrf = "", initialOption}: {csrf?: string; initialOption?: T} = {}) {
  const entry = read(scope, page);
  const [option, setOption] = useState<T>(() => initialOption ?? (choices.includes(entry?.option as T) ? entry!.option as T : choices[0]));
  const [query, setQuery] = useState(() => entry?.queryId ? tabSearches.get(cacheKey(entry)) || "" : "");
  const [expanded, setExpanded] = useState(() => entry?.expanded === true);
  const [pageNumber, setPageNumber] = useState(() => entry?.queryId && !query ? 1 : validPage(entry?.pageNumber));

  useEffect(() => {
    const saved = read(scope, page);
    if (!saved?.queryId || tabSearches.has(cacheKey(saved)) || !csrf || !crypto.subtle ||
        typeof saved.sealedQuery !== "string" || saved.sealedQuery.length > 2000) return;
    let current = true;
    async function restore(saved: Entry) {
      try {
        const plain = await crypto.subtle.decrypt(algorithm(saved), await searchKey(csrf), decode(saved.sealedQuery!));
        const live = read(scope, page);
        if (current && live?.queryId === saved.queryId) {
          const value = new TextDecoder().decode(plain).slice(0, maxSearchLength);
          setQuery(value);
          setPageNumber(validPage(live?.pageNumber));
        }
      } catch { /* An expired or unreadable search opens with the default query. */ }
    }
    void restore(saved);
    return () => { current = false; };
  }, [scope, page, csrf]);

  function choose(value: string) {
    const allowed = choices.find(choice => choice === value);
    if (!allowed) return;
    setOption(allowed);
    setExpanded(false);
    setPageNumber(1);
    if (scope) write({...read(scope, page), scope, page, option: allowed, expanded: false, pageNumber: 1});
  }

  function expand(value: boolean) {
    setExpanded(value);
    if (scope) write({...read(scope, page), scope, page, option, expanded: value});
  }

  function goToPage(value: number) {
    const pageNumber = validPage(value);
    setPageNumber(pageNumber);
    if (scope) write({...read(scope, page), scope, page, option, pageNumber});
  }

  async function search(text: string) {
    const value = text.slice(0, maxSearchLength);
    setQuery(value);
    setPageNumber(1);
    if (!scope || !csrf) return;
    const previous = read(scope, page);
    if (previous?.queryId) tabSearches.delete(cacheKey(previous));
    const next: Entry = {scope, page, option};
    if (value) {
      next.queryId = encode(crypto.getRandomValues(new Uint8Array(12)));
      if (tabSearches.size >= 64) tabSearches.delete(tabSearches.keys().next().value!);
      tabSearches.set(cacheKey(next), value);
    }
    write(next);
    if (!next.queryId || !crypto.subtle) return;
    try {
      const sealed = await crypto.subtle.encrypt(algorithm(next), await searchKey(csrf), new TextEncoder().encode(value));
      const live = read(scope, page);
      if (live?.queryId === next.queryId) write({...live, sealedQuery: encode(new Uint8Array(sealed))});
    } catch { /* Plain HTTP and restricted browsers retain searches only in this document. */ }
  }
  return {option, choose, query, search, expanded, expand, pageNumber, goToPage};
}
