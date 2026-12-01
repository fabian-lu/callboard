"use client";

import { useMeta } from "@/hooks/data";

/** Renders its children only while new accounts can be created (API: REGISTRATION_OPEN). */
export function IfRegistrationOpen({ children, otherwise = null }: { children: React.ReactNode; otherwise?: React.ReactNode }) {
  const { registrationOpen } = useMeta();
  return <>{registrationOpen ? children : otherwise}</>;
}
