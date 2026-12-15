import { useSyncExternalStore } from "react";
import { currentRole, getAccessToken, onAuthChange } from "./api";

/** Re-renders when the access token changes (sign in, refresh, sign out). */
export function useAuth(): { signedIn: boolean; role: string | null } {
  const token = useSyncExternalStore(onAuthChange, getAccessToken);
  return { signedIn: token !== null, role: token ? currentRole() : null };
}
