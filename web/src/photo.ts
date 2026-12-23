// Photos of questions. The picture is shrunk and re-encoded in the browser before it is sent:
// smaller uploads on mobile data, and re-encoding through a canvas drops the photo's metadata
// (GPS location, camera details). The server reads it into text once and doesn't keep it.

import { api } from "./api";

export const MAX_SIDE = 1600; // px, longest side: enough for small handwriting and exponents
const QUALITY = 0.85;

export interface PhotoReading {
  status: "ok" | "no_question" | "unreadable" | "refused";
  text: string;
  has_diagram: boolean;
  // topic: the page explains a topic (chapter page, notes), and text asks to learn it
  kind?: "question" | "topic";
  message: string;
  photo_read_id: number | null;
}

/** The photo as a JPEG data: URL, longest side at most MAX_SIDE. Throws if the browser can't
 * open it (e.g. an iPhone HEIC file in a browser without HEIC support). */
export async function shrinkPhoto(file: File): Promise<string> {
  const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("no canvas");
  ctx.fillStyle = "#fff"; // transparent PNGs would otherwise turn black in a JPEG
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return canvas.toDataURL("image/jpeg", QUALITY);
}

export function readPhoto(image: string, note: string): Promise<PhotoReading> {
  return api<PhotoReading>("/photos/read", {
    method: "POST",
    body: JSON.stringify({ image, note: note.trim() || null }),
  });
}
