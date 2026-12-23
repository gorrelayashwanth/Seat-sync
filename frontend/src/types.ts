export type PlanSummary = {
  id: number;
  exam_date: string;
  exam_session: string;
  version: number;
  status: string;
  mode: string;
  parent_plan_id: number | null;
  reason: string;
  created_by: string;
  created_at: string;
  violation_count: number;
  stats: Record<string, any>;
  reviewed_by: string | null;
  review_comment: string | null;
  reviewed_at: string | null;
  emergency: boolean;
  emergency_reason: string | null;
  published_at: string | null;
};

export type Assignment = { registration_id: string; roll_number: string; full_name: string; course_code: string; accessible: boolean; room: string; row: number; col: number };

export type RoomDetail = {
  id: number; name: string; capacity: number; rows: number; cols: number; ground_floor: boolean; closed: boolean;
  broken_seats: number[][]; usable_seats: number; empty_rows: number[]; used: boolean;
};

export type Diff = {
  against_version: number | null;
  against_plan_id?: number;
  moved: { roll_number: string; course_code: string; from: { room: string; row: number; col: number }; to: { room: string; row: number; col: number } }[];
  added: string[];
  removed: string[];
};

export type Verifier = {
  ok: boolean;
  violation_count: number;
  by_rule: Record<string, number>;
  violations: { rule: string; message: string }[];
  checked: { students_expected: number; students_seated: number; rooms_used: number; confirmed_rules: number };
  checked_at: string;
};

export type PlanDetail = {
  plan: PlanSummary;
  verifier: Verifier;
  rooms: RoomDetail[];
  courses: { code: string; name: string }[];
  assignments: Assignment[];
  diff_parent: Diff;
  diff_published: Diff | null;
};

export type Explanation = { reasons: string[]; suggestions: string[] };
