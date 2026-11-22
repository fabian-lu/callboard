"use client";

import { createContext, useContext } from "react";

export type AssistantApi = { open: boolean; setOpen: (open: boolean) => void };

export const AssistantContext = createContext<AssistantApi | null>(null);

/** null when the user is signed out (the assistant only exists for signed-in users). */
export const useAssistant = () => useContext(AssistantContext);
