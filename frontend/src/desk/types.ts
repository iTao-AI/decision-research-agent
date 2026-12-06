export type TopWorld = 'desk' | 'enterprise' | 'intake';
export type WorkSurfaceId = 'map' | 'interview' | 'sandbox' | 'brief';
export type MapViewMode = 'asis' | 'tobe';
export type RightRailTab = 'partner' | 'spotlight' | 'horizon';
export type ScopeLane = 'p1' | 'horizon' | 'drop';
export type NodeStatus = 'solid' | 'heat' | 'fog' | 'locked';

export interface ProcessNode {
  id: string;
  step: string;
  title: string;
  owner: string;
  system: string;
  status: NodeStatus;
  metric: string;
  rule: string;
  tobeRole: string;
  tobeTag: string;
  tobeDesc: string;
  rehearsal: string;
  techNote: string;
  detail: string;
}

export interface InterviewGroup {
  id: string;
  role: string;
  target: string;
  done: boolean;
  questions: string[];
}

export interface DeskMaterial {
  id: string;
  title: string;
  meta: string;
  type: 'csv' | 'text' | 'pdf' | 'research';
  locked: boolean;
  content: string;
}

export interface ScopeItem {
  id: string;
  title: string;
  weeks: number;
  costWan: number;
  reuse: string;
  lane: ScopeLane;
}

export interface HorizonMeta {
  status: 'seeded' | 'researching' | 'ready';
  label: string;
  notes: string;
}

export interface AgentTask {
  id: string;
  name: string;
  task: string;
  status: 'idle' | 'done';
  output: string;
}

export interface EnterpriseCandidate {
  id: string;
  title: string;
  clients: string[];
  reuseScore: string;
  estRevenue: string;
  promoted: boolean;
  summary: string;
}

export interface ChatMessage {
  role: 'user' | 'ai';
  text: string;
}

export interface SandboxParams {
  budgetWan: number;
  reductionPct: number;
  lossPerOrder: number;
}

export interface Phase1Stats {
  p1Count: number;
  totalWeeks: number;
  totalCost: string;
  annualWan: string;
  overBudget: boolean;
  paybackDays: number;
}

export interface DeskState {
  world: TopWorld;
  activeSurface: WorkSurfaceId;
  grownSurfaces: WorkSurfaceId[];
  mapView: MapViewMode;
  rehearsalStep: number;
  fogCleared: boolean;
  patternApplied: boolean;
  postLaunchActive: boolean;
  selectedNodeId: string;
  leftOpen: boolean;
  rightOpen: boolean;
  rightTab: RightRailTab;
  activeMaterialId: string;
  aiBusyText: string | null;
  sandbox: SandboxParams;
  scopeItems: ScopeItem[];
  agents: AgentTask[];
  nodes: ProcessNode[];
  interviews: InterviewGroup[];
  materials: DeskMaterial[];
  horizonDetails: Record<string, HorizonMeta>;
  enterpriseCandidates: EnterpriseCandidate[];
  chatLog: ChatMessage[];
}
