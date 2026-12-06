import type { DeskState, Phase1Stats } from '../types';

export function createInitialDeskState(): DeskState {
  return {
    world: 'desk',
    activeSurface: 'map',
    grownSurfaces: ['map', 'interview'],
    mapView: 'asis',
    rehearsalStep: -1,
    fogCleared: false,
    patternApplied: false,
    postLaunchActive: false,
    selectedNodeId: 'n_handoff',
    leftOpen: true,
    rightOpen: true,
    rightTab: 'partner',
    activeMaterialId: 'm_csv',
    aiBusyText: null,
    sandbox: {
      budgetWan: 12,
      reductionPct: 55,
      lossPerOrder: 650,
    },
    scopeItems: [
      { id: 'sc_bot', title: '企微 15 分钟未认领自动升级提醒', weeks: 2, costWan: 3.6, reuse: '复用企微升级卡片 + 只读轮询', lane: 'p1' },
      { id: 'sc_pool', title: '换班前 10 分钟在途单清池看板', weeks: 1, costWan: 1.8, reuse: '轻量前端视图', lane: 'p1' },
      { id: 'sc_predict', title: '异常放行超时预测与智能分单模型', weeks: 6, costWan: 14.0, reuse: '需历史训练数据 · 后台研究中', lane: 'horizon' },
      { id: 'sc_erp', title: 'ERP 核心审批流重构与低风险免审', weeks: 10, costWan: 24.0, reuse: '触碰财务权限 · 建议二期', lane: 'horizon' },
    ],
    agents: [
      { id: 'ag_proto', name: 'Prototype Agent', task: '生成企微 15 分钟升级交互卡片 Demo', status: 'idle', output: '已回流：企微认领卡片交互原型 v1（支持值班员一键接手与超时抄送）' },
      { id: 'ag_code', name: 'Coding Agent (Codex)', task: '产出 ERP 只读轮询接口与 Webhook 脚手架', status: 'idle', output: '已回流：PR #204 草案（只读队列轮询 + 幂等去重 + 9 个单元测试全过）' },
      { id: 'ag_eval', name: 'Eval Agent', task: '基于 8 笔异常样本跑边界与误提醒评测', status: 'idle', output: '已回流：边界评测通过率 100%，财务双人复核拦截 0 漏放' },
    ],
    nodes: [
      {
        id: 'n_intake', step: '01', title: '客户提单与补料', owner: '客户 / 客服前端', system: '企微外部群',
        status: 'solid', metric: '耗时 20 分（4.2%）', rule: '补齐资料群内回复',
        tobeRole: '保持人工', tobeTag: '无需改造', tobeDesc: '维持现有客户体验，仅在后台自动捕获回复时间戳。',
        rehearsal: '12:03 · 客户上传 ORD-106 补料并回复群消息（耗时 3 分钟）',
        techNote: '企微消息回调只读订阅（已有标准权限）',
        detail: '已核实：8 笔超时订单中外部响应平均仅 2.5 分钟，并非真实瓶颈。',
      },
      {
        id: 'n_pool', step: '02', title: 'ERP 放行待处理池', owner: '履约值班组', system: '内部 ERP 队列',
        status: 'heat', metric: '滞留 460 分（95.8%）', rule: '无超时提醒，依赖人工刷新',
        tobeRole: 'AI 只读值守', tobeTag: '复用连接器', tobeDesc: '每 5 分钟只读轮询“已补料未认领”单据，不改动 ERP 核心审批逻辑。',
        rehearsal: '12:18 · AI 监测到 ORD-106 已静置 15 分钟无人认领，自动触发升级卡片',
        techNote: '复用 MKE「ERP 只读轮询连接器」，零核心代码入侵',
        detail: '核心瓶颈区：客户补料后订单在池中平均静置 57.5 分钟。',
      },
      {
        id: 'n_handoff', step: '03', title: '午间换班交接', owner: '待核实（疑似无主）', system: '交班口头 + 内部群',
        status: 'fog', metric: '业务迷雾 · 未聊透', rule: '未知：离岗是否有强制清池？',
        tobeRole: '人机协同交接', tobeTag: '15 分自动升级', tobeDesc: '15 分钟未认领自动 @ 当班员，30 分钟抄送主管；换班前 10 分钟推送在途清池单。',
        rehearsal: '12:22 · 午班值班员在企微卡片点击「我来接手」，主管同步收到闭环回执',
        techNote: '复用「企微 15 分钟升级卡片」模块（华南仓已验证）',
        detail: 'ORD-106 午间滞留 95 分钟，尚不清楚是群漏看还是 ERP 权限交接卡顿。点击导入访谈纪要点亮此迷雾。',
      },
      {
        id: 'n_finance', step: '04', title: '财务复核与放行', owner: '财务风控', system: 'ERP 审批流',
        status: 'locked', metric: '含内部合规红线', rule: '超 90 分钟延迟须总监审批',
        tobeRole: '强制人工拍板', tobeTag: '合规守卫护航', tobeDesc: '严格保留人工终审与双人复核红线，AI 仅附带完整证据链辅助快速放行。',
        rehearsal: '12:26 · 完成放行！ORD-106 总耗时由 98 分钟降至 23 分钟（降幅 76.5%）',
        techNote: 'DRA v0.2.1 受控词与授权守卫保护内部底价与风控条款',
        detail: '本地锁定文件《SLA 违约补偿备忘_仅内部.pdf》存在财务审批红线，一期方案严禁自动化绕过。',
      },
    ],
    interviews: [
      { id: 'iq1', role: '值班主管（业务侧）', target: '午间换班交接', done: false, questions: ['12:00–13:30 换班时，在途等回复的订单是通过群消息还是系统转派？', '回复后 15 分钟未认领自动 @ 当班员并抄送主管，一线接受度如何？'] },
      { id: 'iq2', role: 'IT 架构师（系统侧）', target: 'ERP 放行待处理池', done: false, questions: ['ERP 待处理队列能否开放只读查询接口（每 5 分钟轮询）？', '不改动核心审批权限前提下，企微提醒机器人安全审批需几天？'] },
    ],
    materials: [
      {
        id: 'm_csv', title: '订单细分环节计时.csv', meta: '8 笔 · 示例计时', type: 'csv', locked: false,
        content: '8 笔已放行订单合计延迟 480 分钟：\n• 外部回复：20 分钟（4.2%）\n• 内部交接：460 分钟（95.8%，均值 57.5 分）\n• 峰值：ORD-106 午间滞留 95 分钟。',
      },
      {
        id: 'm_note', title: '早班现场观察纪要.txt', meta: '2 段 · 示例纪要', type: 'text', locked: false,
        content: '第 1 段：系统未区分客户已回复与内部接手时间。\n第 2 段：ORD-106 午间换班期间客户早已回复，但因原值班员离岗无人认领。',
      },
      {
        id: 'm_sla', title: 'SLA 违约补偿备忘_仅内部.pdf', meta: '示例隐私标记 · 仅内部', type: 'pdf', locked: true,
        content: '【仅内部讨论 · 不得外发模型】单笔延迟超 90 分钟须运营总监审批 5% 服务费抵扣。本文件仅用于本地核算，已自动阻断外发。',
      },
    ],
    horizonDetails: {
      sc_predict: { status: 'researching', label: '研究 Agent 已整理 2 份方案', notes: '已静默收集一期 8 笔异常特征与华南仓排班规律；后台研究 Agent 梳理了基于队列深度与换班窗口的预测模型架构。' },
      sc_erp: { status: 'seeded', label: '等待派发后台沙箱预研', notes: '已自动继承一期 ERP 接口边界与财务双人复核红线，待派发后台 PoC Agent 进行脱敏审批沙箱验证。' },
    },
    enterpriseCandidates: [
      {
        id: 'ec1', title: '标准插件：「多班次无主队列自动升级引擎」', clients: ['华南仓（已上线 -54%）', '华东履约（一期 PoC）', '华北售后（二期蓄力）'],
        reuseScore: '92% 同构', estRevenue: '预计可覆盖 12+ 存量客户增购', promoted: false,
        summary: '3 家客户均存在“外部异步补料 + 人工轮班认领断层”痛点。已沉淀只读轮询连接器与企微/飞书升级卡片，具备抽离为独立标准模块条件。',
      },
      {
        id: 'ec2', title: '能力包：「企业受控词与合规边界守卫」', clients: ['华东履约（SLA 备忘拦截）', '客服试点（财务底线拦截）'],
        reuseScore: '85% 同构', estRevenue: '高客单价企业标配安全卖点', promoted: false,
        summary: '源自 DRA v0.2.1 原生授权守卫，可作为所有企业 AI 落地项目的前置合规组件复用。',
      },
    ],
    chatLog: [
      { role: 'ai', text: '这里用虚构的华东履约案例演练改造与交付，所有操作只在当前页面生效。需要核对实际调查材料时，可打开「本地证据」。' },
    ],
  };
}

export function computePhase1Stats(state: DeskState): Phase1Stats {
  const p1 = state.scopeItems.filter((i) => i.lane === 'p1');
  const totalWeeks = p1.reduce((sum, x) => sum + x.weeks, 0);
  const totalCost = p1.reduce((sum, x) => sum + x.costWan, 0);
  const savedOrdersMonth = Math.round(120 * (state.sandbox.reductionPct / 100));
  const annualWan = ((savedOrdersMonth * state.sandbox.lossPerOrder * 12) / 10000).toFixed(1);
  const overBudget = totalCost > state.sandbox.budgetWan;
  const paybackDays =
    totalCost > 0
      ? Math.max(7, Math.round((totalCost * 10000) / Math.max(1, (savedOrdersMonth * state.sandbox.lossPerOrder) / 30)))
      : 0;
  return {
    p1Count: p1.length,
    totalWeeks,
    totalCost: totalCost.toFixed(1),
    annualWan,
    overBudget,
    paybackDays,
  };
}
