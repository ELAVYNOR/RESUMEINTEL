export type CheckState = "pass" | "fail" | "unavailable" | "not_applicable";

export type VerificationStatus = "verified" | "limited" | "needs_revision" | "failed";

export type ScorerName = "ats" | "hr" | "technical";

export type ScoreSet = {
  content_hash: string | null;
  draft_version: string | null;
  rubric_version: string | null;
  reviewers: string[];
  available: boolean;
  scores: Record<ScorerName, { score: number | null; available: boolean }>;
  variant?: string;
  artifact_id?: string;
};

export type FitItem = {
  section: string;
  item_id: string;
  expected: string;
  observed: string;
  reason: string;
  material: boolean;
  disposition: "defect" | "trimmed_to_fit" | "review";
};

export type VariantVerification = {
  variant: string;
  artifact_id: string;
  content_hash: string;
  draft_version: string;
  checks: { name: string; status: "pass" | "fail"; evidence: string }[];
  coverage: Record<string, { score: number; not_in_pdf: string[] }>;
  removed: { section: string; text: string; reason: string; material: boolean }[];
  fit_report: FitItem[];
  final_scores: Partial<Record<ScorerName, number | null>>;
  score_set: ScoreSet;
  visual_review: { status: CheckState; reason: string };
  final_review: {
    findings: { severity: string; correction: string }[];
    candidate_gaps: string[];
  } | null;
  layout_review: {
    findings: { id: string; severity: string; section: string; correction: string }[];
  } | null;
};

export type Verification = {
  status: VerificationStatus;
  checks: Record<string, CheckState>;
  variants: VariantVerification[];
  scores: {
    initial: ScoreSet | null;
    selected: ScoreSet | null;
    final: ScoreSet[];
    changes: string[];
  };
  title_check: { title?: string; status?: string; reason?: string; alternative?: string };
  correction: "not_needed" | "applied" | "rejected";
  correction_log: { type: string; status: string; reason: string }[];
  draft_version: string;
  unavailable_checks: string[];
};
