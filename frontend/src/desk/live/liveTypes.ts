import type { Draft } from '../../fieldwork/diagnosisClient';

export type {
  Citation, Draft, DraftSummary, Material, Project as DiagnosisProject, ProjectSummary,
  Proposal, Run, RunIntent,
} from '../../fieldwork/diagnosisClient';

export type DraftConflictState = { serverDraft: Draft };

export type ProactiveNudge = {
  tone: 'indigo' | 'amber' | 'sage';
  title: string;
  detail: string;
  question?: string;
  actionLabel?: string;
};
