"use client";

import { PortalRecovery } from "../components/PortalRecovery";

export default function ErrorPage({ reset }: { reset: () => void }) {
  return <PortalRecovery reset={reset} />;
}
