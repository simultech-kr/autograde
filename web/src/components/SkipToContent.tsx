"use client";

import { PortalLink } from "./PortalLocation.tsx";

// A native fragment change fires popstate, which revalidates the instructor
// session and resets the results panel. Skipping the menu is only a focus move.
export function SkipToContent() {
  return <PortalLink className="skip-link" href="#main" onFollow={() => {
    const main = document.getElementById("main");
    main?.focus({preventScroll: true});
    main?.scrollIntoView?.({block: "start"});
  }}>본문으로 이동</PortalLink>;
}
