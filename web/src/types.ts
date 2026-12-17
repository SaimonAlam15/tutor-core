// Mirrors app/safety/schemas.py and app/sessions/schemas.py. Keep in step with the API.

export type ReviewOutcome = "false_alarm" | "monitor" | "contact_parent" | "escalate";

export const OUTCOMES: { value: ReviewOutcome; label: string; help: string }[] = [
  { value: "false_alarm", label: "False alarm", help: "Nothing worrying: flagged by mistake." },
  { value: "monitor", label: "Monitor", help: "Worth noting; watch this student's next sessions." },
  { value: "contact_parent", label: "Contact parent", help: "A linked parent should be told." },
  {
    value: "escalate",
    label: "Escalate",
    help: "Serious: beyond a parent call (school, safeguarding lead, help line).",
  },
];

export interface FlagStudent {
  id: string;
  display_name: string;
  grade: number;
  login: string;
}

export interface FlagParent {
  display_name: string;
  email: string | null;
}

export interface FlagSummary {
  id: number;
  created_at: string;
  student: FlagStudent | null;
  session_id: string;
  question: string;
  student_input: string | null;
  tutor_message: string;
  reviewed_at: string | null;
  outcome: ReviewOutcome | null;
}

export interface FlagPage {
  total: number;
  items: FlagSummary[];
}

export interface TutorReply {
  step: string;
  message: string;
  answer_verdict?: "correct" | "incorrect" | "not_an_attempt" | null;
  verification?: { status: "verified" | "corrected" | "unverified" | "unchecked" } | null;
  flags: {
    safety_concern: boolean;
    off_topic: boolean;
    safety_level?: "none" | "check_in" | "urgent";
  };
}

export interface TurnView {
  position: number;
  action: string;
  student_input: string | null;
  step: string;
  reply: TutorReply;
  created_at: string;
}

export interface FlagDetail extends FlagSummary {
  review_note: string | null;
  reviewed_by: string | null;
  parents: FlagParent[];
  flagged_position: number;
  turns: TurnView[];
}

// --- student app: mirrors app/students/schemas.py and app/sessions/schemas.py ---

export type Board = "cambridge" | "edexcel";
export type Language = "English" | "English + Bangla";
export type SessionStatus = "open" | "solved" | "solution_shown";
export type ActionType = "hint" | "answer" | "solution" | "explain";

export const BOARDS: { value: Board; label: string }[] = [
  { value: "cambridge", label: "Cambridge" },
  { value: "edexcel", label: "Pearson Edexcel" },
];
export const LANGUAGES: Language[] = ["English", "English + Bangla"];
export const GRADES = [6, 7, 8, 9, 10];

export interface StudentProfile {
  id: string;
  display_name: string;
  grade: number;
  board: Board;
  language: Language;
  interests: string;
}

export interface SessionSummary {
  id: string;
  subject: string;
  grade: number;
  question: string;
  status: SessionStatus;
  attempts_used: number;
  attempts_left: number;
  hints_given: number;
  can_request_solution: boolean;
  created_at: string;
}

export interface SessionDetail extends SessionSummary {
  turns: TurnView[];
}

export interface ActionResponse {
  session: SessionSummary;
  turns: TurnView[];
}

export interface InviteCreated {
  token: string;
  invitee_role: string;
  expires_at: string;
}
