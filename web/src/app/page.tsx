"use client";

import { InstructorDashboard } from "../features/results/InstructorDashboard";
import { useFacultySession } from "./useFacultySession";
import { MaintenanceProvider } from "./MaintenanceProvider";

// This shell renders no principal, student, score or CSRF information on the server.
export default function Page() {
  const {ended, onSession} = useFacultySession();
  return ended ? null : <MaintenanceProvider audience="instructor"><InstructorDashboard onSession={onSession} /></MaintenanceProvider>;
}
