import { Link } from "react-router-dom";

/** The box a parent ticks before a child can use the tutor. `name` is the child's, if known.
 * The notice opens in a new tab so a half-filled form isn't lost. */
export function ConsentCheck({
  name,
  checked,
  onChange,
}: {
  name?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <label className="choice">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        required
      />
      <span>
        I'm {name ? `${name}'s` : "this child's"} parent or guardian. I've read the{" "}
        <Link to="/privacy" target="_blank">
          privacy notice
        </Link>{" "}
        and agree to {name ?? "them"} using the AI tutor.
      </span>
    </label>
  );
}
