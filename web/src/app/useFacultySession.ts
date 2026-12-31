"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { watchFacultySeat } from "../../../src/autograde/instructor_seat.js";
import type { Bootstrap } from "../lib/contracts/instructor";

// Keep the first login bound to the entire page, even if history navigation
// temporarily drops the dashboard's identity or reissues its bootstrap.
export function useFacultySession() {
  const [ended, setEnded] = useState(false);
  const current = useRef<{scope: string; watch: ReturnType<typeof watchFacultySeat>} | null>(null);
  const onSession = useCallback((session: Bootstrap) => {
    const {session_scope: scope, csrf, session_remaining_seconds: remaining} = session;
    if (current.current) {
      if (current.current.scope !== scope) current.current.watch.finish();
    } else if (scope && remaining) {
      current.current = {scope, watch: watchFacultySeat(scope, csrf, remaining, () => setEnded(true))};
    }
  }, []);
  useEffect(() => () => {
    current.current?.watch.dispose();
    current.current = null;
  }, []);
  return {ended, onSession};
}
