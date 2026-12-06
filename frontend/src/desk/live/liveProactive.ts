import { activeDiagnosis } from '../../fieldwork/diagnosisProposals';
import type { DiagnosisProject, ProactiveNudge, Proposal } from './liveTypes';

function hasUnreadSupplement(project: DiagnosisProject) {
  return project.materials.some((material) => material.active && material.replaces &&
    !project.latest_proposal?.source_material_ids?.includes(material.id));
}

export function deriveProactiveNudge(project: DiagnosisProject): ProactiveNudge {
  const active = project.materials.filter((material) => material.active);
  const granted = active.filter((material) => material.granted);
  if (!active.length) {
    return { tone: 'indigo', title: '导入第一批现场材料', detail: '支持文本、Markdown、CSV。配置 MKE 后可导入短文本层 PDF。' };
  }
  if (!project.destination) {
    return { tone: 'sage', title: '离线本地模式', detail: '可核对原文、编辑并保存人工工作稿。' };
  }
  if (project.runs.some((run) => activeDiagnosis.has(run.status))) {
    return { tone: 'indigo', title: '诊断研判进行中', detail: '分析期间可以继续编辑工作稿。' };
  }
  if (!granted.length) {
    return { tone: 'amber', title: '暂无已授权的现行材料', detail: '在左侧逐份核对要授权给诊断目的地的材料版本。' };
  }
  if (hasUnreadSupplement(project) && project.latest_proposal) {
    return { tone: 'indigo', title: '有补件尚未纳入最新建议依据', detail: '核对补件的模型授权后可准备比较问题。',
      actionLabel: '填入补件研判问题', question: '对比补件前后的依据，核心归因和下一步验证重点发生了哪些变化？' };
  }
  if (!project.latest_proposal) {
    return { tone: 'indigo', title: '可以准备首轮研判', detail: '先确认实际问题及模型目的地，再开始诊断。',
      actionLabel: '填入首轮研判问题', question: '请梳理核心瓶颈、关键证据、信息缺口与下一步最小验证动作。' };
  }
  return { tone: 'sage', title: '核对建议和出处', detail: '查看最新建议的原文锚点，再决定哪些内容放入工作稿。' };
}

export function suggestDiagnosticQuestions(project: DiagnosisProject): string[] {
  return [
    ...(hasUnreadSupplement(project) ? ['对比补件前后的材料，核心归因和下一步验证重点发生了哪些变化？'] : []),
    '梳理当前最值得优先验证的瓶颈、关键依据，以及尚未明朗的信息缺口。',
    ...(project.materials.some((material) => material.active && material.kind === 'csv')
      ? ['结合样本表中的数值分布与缺失项，判断是否存在口径偏差或样本盲区？'] : []),
  ];
}

export function getPreviousProposal(project: DiagnosisProject): Proposal | null {
  const previousId = project.latest_proposal?.previous_proposal_id;
  return project.proposals.find((proposal) => proposal.id === previousId) ?? null;
}

export function hasAuthorizedMaterial(project: DiagnosisProject) {
  return Boolean(project.destination && project.materials.some((material) => material.granted));
}
