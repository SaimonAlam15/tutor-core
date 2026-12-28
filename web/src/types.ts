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
  from_photo?: boolean;
  student_input: string | null;
  tutor_message: string;
  reviewed_at: string | null;
  outcome: ReviewOutcome | null;
  erased_on?: string | null; // the account is being deleted: this goes too, reviewed or not
}

export interface FlagPage {
  total: number;
  items: FlagSummary[];
}

export interface TutorReply {
  step: string;
  message: string;
  answer_verdict?: "correct" | "correct_step" | "incorrect" | "not_an_attempt" | null;
  verification?: { status: "verified" | "corrected" | "unverified" | "unchecked" } | null;
  flags: {
    safety_concern: boolean;
    off_topic: boolean;
    safety_level?: "none" | "check_in" | "urgent";
    above_level?: boolean; // the question needs maths from a later grade (not a safety flag)
    homework_problem?: boolean; // Learn: the student typed a specific problem (offer Solve)
    learn_instead?: boolean; // Solve's first reply: this is a topic, Learn fits it better
  };
  check_question?: string | null; // Learn: an optional quick check; Solve: a practice question
  problem?: string | null; // Learn, with flags.homework_problem: the problem to solve in Solve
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
export type ActionType = "hint" | "answer" | "solution" | "explain" | "message";
// solve: one problem with hints and tries; learn: a chat that explains a topic
export type SessionMode = "solve" | "learn";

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
  has_consent?: boolean; // a parent agreed; without it the tutor refuses questions
}

export interface SessionSummary {
  id: string;
  mode: SessionMode;
  subject: string;
  grade: number;
  question: string;
  status: SessionStatus;
  attempts_used: number;
  attempts_left: number;
  hints_given: number;
  above_level?: boolean;
  from_photo?: boolean; // the question was read from a photo
  learn_instead?: boolean; // sent to Solve but it's a topic: the tutor pointed to Learn
  can_request_solution: boolean;
  from_session_id?: string | null; // the session this one was started from
  created_at: string;
}

export interface SessionDetail extends SessionSummary {
  turns: TurnView[];
  // the same question's chat in the other mode: a switch reopens it instead of starting anew
  other_mode_session_id?: string | null;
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

// --- parent app: mirrors app/parents/schemas.py and app/reports/schemas.py ---

export type ReportFrequency = "daily" | "weekly" | "monthly" | "off";

export const REPORT_FREQUENCIES: { value: ReportFrequency; label: string }[] = [
  { value: "daily", label: "Daily" },
  { value: "weekly", label: "Weekly" },
  { value: "monthly", label: "Monthly" },
  { value: "off", label: "Off" },
];

export interface ParentProfile {
  id: string;
  display_name: string;
  report_frequency: ReportFrequency;
}

/** A linked child's account, as the parent sees it. */
export interface ChildProfile extends StudentProfile {
  has_consent: boolean;
  deletion_due: string | null; // set while the account is waiting to be deleted
  link_requests: number; // adults waiting for this parent to approve them
}

export interface LinkRequest {
  id: number;
  display_name: string;
  email: string | null;
  asked_at: string;
}

export interface ChildAdults {
  adults: { parent_id: string; display_name: string; linked_at: string; is_you: boolean }[];
  requests: LinkRequest[];
  limit: number;
}

/** A child this parent is waiting to be linked to. */
export interface MyLinkRequest {
  child_name: string;
  asked_at: string;
}

/** GET /admin/families */
export interface AdminFamily {
  student_id: string;
  display_name: string;
  grade: number;
  login: string;
  has_consent: boolean;
  adults: { parent_id: string; display_name: string; email: string | null; linked_at: string }[];
  requests: LinkRequest[];
}

export interface InvitePreview {
  inviter_name: string;
  inviter_role: "student" | "parent";
  invitee_role: "student" | "parent";
  expires_at: string;
}

export interface InviteAccepted {
  parent_id: string;
  student_id: string;
  linked_with: string;
  status: "linked" | "waiting"; // waiting: the child's other parent has to approve it
}

export interface ChildReport {
  student_id: string;
  display_name: string;
  grade: number;
  days: number;
  since: string;
  until: string;
  sessions: number;
  solved: number;
  solved_first_try: number;
  solution_shown: number;
  still_open: number;
  hints_used: number;
  attempts: number;
  topics: { topic: string; sessions: number; solved: number }[];
  learn_sessions: number; // Learn chats (not counted in sessions)
  explored_topics: string[];
  by_day: { day: string; sessions: number }[];
  recent: SessionSummary[];
}
