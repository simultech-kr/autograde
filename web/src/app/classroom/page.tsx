"use client";

import { ClassroomDashboard } from "../../features/classroom/ClassroomDashboard";
import { useFacultySession } from "../useFacultySession";
import { MaintenanceProvider } from "../MaintenanceProvider";

export default function ClassroomPage() {
  const {ended, onSession} = useFacultySession();
  return ended ? null : <MaintenanceProvider audience="instructor"><ClassroomDashboard onSession={onSession} /></MaintenanceProvider>;
}
