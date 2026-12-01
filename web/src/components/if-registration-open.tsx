"use client";

import { useMeta } from "@/hooks/data";

/** Renders its children only while new accounts can be created (API: REGISTRATION_OPEN). */
export function IfRegistrationOpen({ children, otherwise = null }: { children: React.ReactNode; otherwise?: React.ReactNode }) {
  const { registrationOpen, isLoading } = useMeta();
  if (isLoading) return null; // neither variant until the site settings are known (no flash of the wrong one)
  return <>{registrationOpen ? children : otherwise}</>;
}
