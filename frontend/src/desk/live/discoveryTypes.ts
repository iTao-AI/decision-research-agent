import type { Project } from '../../fieldwork/diagnosisClient';

export type DiscoveryViewSource = 'confirmed' | 'candidate';

export type DiscoveryStatus =
  | 'verified'
  | 'bottleneck'
  | 'fog'
  | 'hypothesis'
  | 'compliance_locked';

export interface EvidenceLocator {
  material_id: string;
  anchor: string;
}

export interface DiscoveryEntity {
  id: string;
  kind: 'system' | 'role' | 'rule' | 'metric';
  name: string;
  summary: string;
  status: DiscoveryStatus;
  citations: EvidenceLocator[];
}

export interface DiscoveryNode {
  id: string;
  order: number;
  title: string;
  owner: string | null;
  system_ids: string[];
  status: DiscoveryStatus;
  metric_summary: string | null;
  unknowns: string[];
  citations: EvidenceLocator[];
}

export interface DiscoveryEdge {
  from_node_id: string;
  to_node_id: string;
  label: string;
  friction_note: string | null;
  status: DiscoveryStatus;
  citations: EvidenceLocator[];
}

export interface BusinessHypothesis {
  id: string;
  statement: string;
  disconfirming_check: string;
  target_node_ids: string[];
  citations: EvidenceLocator[];
}

export interface WorldModel {
  suggested_title: string;
  summary: string;
  entities: DiscoveryEntity[];
  nodes: DiscoveryNode[];
  edges: DiscoveryEdge[];
  hypotheses: BusinessHypothesis[];
}

export interface InterviewQuestion {
  id: string;
  text: string;
  why_it_matters: string;
  citations: EvidenceLocator[];
}

export interface InterviewGroup {
  id: string;
  stakeholder_role: string;
  target_node_ids: string[];
  questions: InterviewQuestion[];
  completed: boolean;
  linked_transcript_material_id: string | null;
}

export interface InterviewKit {
  groups: InterviewGroup[];
}

export interface DiscoveryOmittedEntry {
  material_id?: string;
  title?: string;
  reason: string;
  count?: number;
}

export interface DiscoveryStatusChange {
  node_id: string;
  from: DiscoveryStatus;
  to: DiscoveryStatus;
}

export interface DiscoveryDiff {
  added_node_ids: string[];
  removed_node_ids: string[];
  status_changes: DiscoveryStatusChange[];
}

export interface DiscoveryRun {
  id: string;
  question: string;
  destination: string;
  status: 'running' | 'ready' | 'failed' | 'cancelled' | 'interrupted';
  error: string | null;
}

export interface ConfirmedDiscovery {
  revision: number;
  world_model: WorldModel;
  interview_kit: InterviewKit;
  candidate_run_id: string | null;
  has_manual_edits: boolean;
  based_on_material_ids: string[];
}

export interface DiscoveryCandidate {
  run_id: string;
  base_revision: number;
  previous_candidate_run_id: string | null;
  world_model: WorldModel;
  interview_kit: InterviewKit;
  diff: DiscoveryDiff;
  based_on_material_ids: string[];
  read_log: EvidenceLocator[];
  omitted: DiscoveryOmittedEntry[];
  runtime?: {
    model_calls?: number;
    tool_calls?: number;
    input_tokens?: number;
    output_tokens?: number;
    usage_reported_calls?: number;
  };
  stale: boolean;
  materials_changed: boolean;
  authorization_changed: boolean;
}

export interface WorldModelEnvelope {
  revision: number;
  confirmed: ConfirmedDiscovery | null;
  candidate: DiscoveryCandidate | null;
  runs: DiscoveryRun[];
}

export interface IntakeMaterialInput {
  title: string;
  kind: 'text' | 'csv';
  content: string;
}

export interface IntakeRequest {
  key: string;
  title?: string;
  notes?: string;
  materials?: IntakeMaterialInput[];
}

export interface IntakeResponse {
  project: Project;
  suggested_title: string;
  initial_world_model: null;
}
