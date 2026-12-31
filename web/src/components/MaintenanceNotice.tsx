"use client";

import { createContext, useContext } from "react";

export type Notice = {heading: string; message: string; urgent: boolean};
export const MaintenanceContext = createContext<Notice | null>(null);

export function MaintenanceNotice({ audience }: { audience: "student" | "instructor" }) {
  const notice = useContext(MaintenanceContext);
  if (!notice) return null;
  return <div data-maintenance={audience} role="status" aria-atomic="true" className="ag-check"
    data-level={notice.urgent ? "attention" : "routine"}>
    <strong>{notice.heading}</strong><span>{notice.message}</span>
  </div>;
}
