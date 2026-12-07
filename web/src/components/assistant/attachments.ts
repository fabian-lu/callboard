"use client";

import { toast } from "sonner";
import { api } from "@/lib/api";

export const UPLOAD_ACCEPT = ".pdf,.docx,.txt,.md,.markdown,.tex,application/pdf,text/plain,text/markdown";

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",", 2)[1] ?? "");
    r.onerror = () => reject(new Error("The file could not be read."));
    r.readAsDataURL(file);
  });
}

function textToBase64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

/**
 * Uploads in the chat: the API turns PDF/Word/text into plain text, and the assistant gets that text.
 * (Most models behind Ollama's OpenAI-compatible endpoint can't read PDFs directly; plain text works everywhere.)
 */
export const attachmentsConfig = {
  enabled: true,
  accept: UPLOAD_ACCEPT,
  maxSize: 25 * 1024 * 1024,
  onUpload: async (file: File) => {
    const r = await api<{ text: string; pages: number | null; truncated: boolean }>("/api/me/extract-text", {
      json: { filename: file.name, data_base64: await fileToBase64(file) },
    });
    const head = `[Uploaded file: ${file.name}${r.pages ? `, ${r.pages} pages` : ""}${r.truncated ? ", only the first part is included" : ""}]\n\n`;
    return { type: "data" as const, value: textToBase64(head + r.text), mimeType: "text/plain", metadata: { filename: file.name } };
  },
  onUploadFailed: (e: { message: string }) => {
    toast.error(e.message || "Upload failed");
  },
};
