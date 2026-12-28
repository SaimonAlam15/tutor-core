import { useState } from "react";

/** A link to copy, with the phone's share sheet (WhatsApp etc.) where the browser has one. */
export function CopyLink({
  link,
  label,
  shareTitle,
}: {
  link: string;
  label: string;
  shareTitle: string;
}) {
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
    } catch {
      setError("Couldn't copy. Select the link and copy it yourself.");
    }
  }

  async function share() {
    await navigator.share({ title: shareTitle, url: link }).catch(() => {});
  }

  return (
    <>
      <div className="answer-row">
        <input readOnly value={link} aria-label={label} onFocus={(e) => e.target.select()} />
        <button type="button" onClick={copy}>
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      {"share" in navigator && (
        <button type="button" className="secondary top-gap" onClick={share}>
          Share link
        </button>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </>
  );
}
