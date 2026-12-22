import { type ChangeEvent, useEffect, useRef, useState } from "react";
import { ApiError } from "../api";
import { type PhotoReading, readPhoto, shrinkPhoto } from "../photo";

/** "Add a photo" for the ask box. On a phone the file picker offers the camera or the gallery.
 * The photo is read into text by the server; onRead gets that text to put in the box. */
export function PhotoPicker({
  note,
  disabled,
  onRead,
  onCleared,
}: {
  note: string; // what the student has typed so far, sent along (e.g. "only part b")
  disabled?: boolean;
  onRead: (reading: PhotoReading) => void;
  onCleared: () => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [reading, setReading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => () => void (preview && URL.revokeObjectURL(preview)), [preview]);

  function clear() {
    setPreview(null);
    setError(null);
    if (input.current) input.current.value = "";
    onCleared();
  }

  async function choose(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    setPreview(URL.createObjectURL(file));
    setReading(true);
    try {
      let image: string;
      try {
        image = await shrinkPhoto(file);
      } catch {
        throw new Error("That photo couldn't be opened. Try a JPEG or PNG photo instead.");
      }
      const result = await readPhoto(image, note);
      if (result.status === "ok") {
        onRead(result);
      } else {
        setError(result.message);
        setPreview(null);
        onCleared();
      }
    } catch (err) {
      setError(
        err instanceof ApiError || err instanceof Error ? err.message : "Could not read the photo.",
      );
      setPreview(null);
      onCleared();
    } finally {
      setReading(false);
      if (input.current) input.current.value = ""; // the same photo can be picked again
    }
  }

  return (
    <div className="photo-picker">
      <input
        ref={input}
        id="photo"
        type="file"
        accept="image/jpeg,image/png,image/webp,image/heic,image/heif,image/*"
        className="sr-only"
        onChange={choose}
        disabled={disabled || reading}
      />
      <div className="row">
        <label htmlFor="photo" className={`photo-button${disabled || reading ? " disabled" : ""}`}>
          {preview ? "Use a different photo" : "📷 Add a photo of the question"}
        </label>
        {preview && !reading && (
          <button type="button" className="link" onClick={clear}>
            Remove photo
          </button>
        )}
      </div>
      {preview && (
        <div className="photo-preview">
          <img src={preview} alt="Your photo" />
          {reading && <span>Reading your photo…</span>}
        </div>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
