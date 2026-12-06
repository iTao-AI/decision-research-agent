import type {
  ConfirmedDiscovery,
  DiscoveryRun,
  IntakeRequest,
  IntakeResponse,
  InterviewKit,
  WorldModel,
  WorldModelEnvelope,
} from './discoveryTypes';

const ROOT = '/api/fieldwork/diagnosis';
const enc = encodeURIComponent;

export class DiscoveryApiError extends Error {
  status: number;
  code: string;
  latestRevision?: number;

  constructor(status: number, code: string, message: string, latestRevision?: number) {
    super(message);
    this.name = 'DiscoveryApiError';
    this.status = status;
    this.code = code;
    this.latestRevision = latestRevision;
  }
}

async function sendJson<T>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
  const res = await fetch(`${ROOT}${path}`, {
    ...init,
    mode: 'same-origin',
    redirect: 'error',
    cache: 'no-store',
    headers: {
      Accept: 'application/json',
      ...(init.headers ?? {}),
    },
  });

  if (!res.ok) {
    let code = `HTTP_${res.status}`;
    let message = `请求失败 (${res.status})`;
    let latestRevision: number | undefined;
    try {
      const payload = (await res.json()) as {
        detail?: { code?: string; message?: string; latest_revision?: number } | string;
      };
      if (typeof payload.detail === 'string') {
        message = payload.detail;
      } else if (payload.detail) {
        code = payload.detail.code ?? code;
        message = payload.detail.message ?? message;
        latestRevision = payload.detail.latest_revision;
      }
    } catch {
      if (res.status === 503) message = '业务发现生成服务未配置或暂不可用（503），仍可继续人工作业';
    }
    throw new DiscoveryApiError(res.status, code, message, latestRevision);
  }

  return (await res.json()) as T;
}

export function generateKey(prefix: string): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export const discoveryApi = {
  intake(payload: IntakeRequest): Promise<IntakeResponse> {
    return sendJson<IntakeResponse>('/intake', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  },

  getWorldModel(projectId: string, signal?: AbortSignal): Promise<WorldModelEnvelope> {
    return sendJson<WorldModelEnvelope>(`/projects/${enc(projectId)}/world-model`, { signal });
  },

  getWorldModelRevision(
    projectId: string,
    revision: number,
    signal?: AbortSignal
  ): Promise<ConfirmedDiscovery> {
    return sendJson<ConfirmedDiscovery>(
      `/projects/${enc(projectId)}/world-model?revision=${revision}`,
      { signal }
    );
  },

  synthesizeWorldModel(
    projectId: string,
    payload: { key: string; revision: number; destination: string; question?: string }
  ): Promise<DiscoveryRun> {
    return sendJson<DiscoveryRun>(`/projects/${enc(projectId)}/world-model/synthesize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  },

  cancelSynthesis(projectId: string, runId: string): Promise<DiscoveryRun> {
    return sendJson<DiscoveryRun>(
      `/projects/${enc(projectId)}/world-model/runs/${enc(runId)}/cancel`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      }
    );
  },

  saveWorldModel(
    projectId: string,
    payload: {
      revision: number;
      world_model: WorldModel;
      interview_kit: InterviewKit;
      candidate_run_id?: string;
      reviewed_manual_edits?: boolean;
    }
  ): Promise<ConfirmedDiscovery> {
    return sendJson<ConfirmedDiscovery>(`/projects/${enc(projectId)}/world-model`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  },

  saveInterviewKit(
    projectId: string,
    payload: { revision: number; interview_kit: InterviewKit }
  ): Promise<ConfirmedDiscovery> {
    return sendJson<ConfirmedDiscovery>(`/projects/${enc(projectId)}/interview-kit`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  },
};
