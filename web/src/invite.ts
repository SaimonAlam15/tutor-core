// An invite link opened while signed out is remembered for this tab, so that after signing in
// or creating an account the app goes back to the invite page to accept it.
const KEY = "pendingInvite";

export function rememberInvite(token: string): void {
  sessionStorage.setItem(KEY, token);
}

export function pendingInvite(): string | null {
  return sessionStorage.getItem(KEY);
}

export function forgetInvite(): void {
  sessionStorage.removeItem(KEY);
}

export function inviteLink(token: string): string {
  return `${window.location.origin}/app/invite/${token}`;
}
