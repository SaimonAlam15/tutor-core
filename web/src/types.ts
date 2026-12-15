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
  flags: { safety_concern: boolean; off_topic: boolean };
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
