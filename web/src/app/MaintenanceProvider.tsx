"use client";

import { useEffect, useState, type ReactNode } from "react";
import { watchMaintenance } from "../../../src/autograde/maintenance_notice.js";
import { MaintenanceContext, type Notice } from "../components/MaintenanceNotice.tsx";

// The portal and its modal practice editor share one anonymous schedule probe.
export function MaintenanceProvider({audience, children}: {audience: "student" | "instructor"; children: ReactNode}) {
  const [notice, setNotice] = useState<Notice | null>(null);
  useEffect(() => watchMaintenance({audience, publish: setNotice}), [audience]);
  return <MaintenanceContext.Provider value={notice}>{children}</MaintenanceContext.Provider>;
}
