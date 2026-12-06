import { useEffect, useRef, useState } from 'react';

import { DiagnosisSourceReader } from '../fieldwork/diagnosisEvidence';
import { diagnosisApi, diagnosisError, type Citation, type Material, type Project, type ProjectSummary } from '../fieldwork/diagnosisClient';
import './desk.css';

export default function DeskEvidenceView() {
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    void diagnosisApi.projects(controller.signal).then(
      ({ projects }) => { if (!controller.signal.aborted) setProjects(projects); },
      (cause: unknown) => { if (!controller.signal.aborted) setError(diagnosisError(cause)); },
    );
    return () => controller.abort();
  }, []);

  return (
    <div className="dra-root">
      <header className="dra-topbar">
        <div className="dra-topbar-group">
          <div className="dra-brand">
            <div className="dra-logo" aria-hidden="true">D</div>
            <span className="dra-brand-title">DRA</span>
            <span className="dra-version-chip">Vision v4</span>
          </div>
          <span className="dra-tag dra-tag-real">真实数据 · 本地只读</span>
        </div>
        <div className="dra-topbar-group">
          <a className="dra-btn" href="/desk">返回概念演示</a>
          <a className="dra-btn dra-btn-ink" href="/fieldwork/diagnosis">进入业务诊断</a>
        </div>
      </header>
      <main className="dra-main">
        <section className="dra-container dra-paper dra-evidence">
          <h1 className="dra-h1">本地项目证据</h1>
          <p>选择一个已登记的 v0.2.1 项目，核对材料版本及确切原文。在业务诊断工作台维护材料、授权和工作稿。</p>
          {error ? <p role="alert">无法读取本地项目列表。{error}</p> :
            projects === null ? <p role="status">正在读取本地项目列表…</p> :
            projects.length === 0 ? <p>暂无本地项目。可在业务诊断工作台创建项目。</p> :
            <label>选择本地项目
              <select value={selected} onChange={(event) => setSelected(event.target.value)}>
                <option value="">请选择项目</option>
                {projects.map((project) => <option key={project.id} value={project.id}>{project.title}</option>)}
              </select>
            </label>}
          {selected && <ProjectEvidence key={selected} id={selected} />}
        </section>
      </main>
    </div>
  );
}

function ProjectEvidence({ id }: { id: string }) {
  const [project, setProject] = useState<Project | null>(null);
  const [error, setError] = useState('');
  const [materialId, setMaterialId] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    void diagnosisApi.project(id, controller.signal).then(
      (record) => { if (!controller.signal.aborted) setProject(record); },
      (cause: unknown) => { if (!controller.signal.aborted) setError(diagnosisError(cause)); },
    );
    return () => controller.abort();
  }, [id]);

  if (error) return <p role="alert">无法读取所选项目。{error}</p>;
  if (!project) return <p role="status">正在读取所选项目的材料…</p>;
  const material = project.materials.find((item) => item.id === materialId);
  const href = `/fieldwork/diagnosis?${new URLSearchParams({ project: project.id })}`;

  return (
    <section className="dra-card dra-card-desk" aria-label="所选项目的材料">
      <div className="dra-divider-head">
        <h2>{project.title}</h2>
        <a className="dra-btn" href={href}>在业务诊断打开此项目</a>
      </div>
      {project.materials.length === 0 ? <p>此项目暂无材料。</p> :
        <label>选择材料版本
          <select value={materialId} onChange={(event) => setMaterialId(event.target.value)}>
            <option value="">请选择材料</option>
            {project.materials.map((item) =>
              <option key={item.id} value={item.id}>{item.title} · 第 {item.version} 版{!item.active && ' · 已替换'}</option>
            )}
          </select>
        </label>}
      {material && <MaterialEvidence key={material.id} material={material} project={project} />}
    </section>
  );
}

function MaterialEvidence({ material, project }: { material: Material; project: Project }) {
  const [anchor, setAnchor] = useState(material.anchors[0] ?? '');
  const [citation, setCitation] = useState<Citation | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);

  return (
    <>
      <p>
        <span className={`dra-tag ${material.granted ? 'dra-tag-real' : 'dra-tag-mock'}`}>
          {material.granted ? '已授权给当前诊断目的地' : '未授权给当前诊断目的地'}
        </span>
      </p>
      {material.anchors.length > 0 ? (
        <>
          <label>原文锚点
            <select value={anchor} onChange={(event) => setAnchor(event.target.value)}>
              {material.anchors.map((value) => <option key={value}>{value}</option>)}
            </select>
          </label>
          <button className="dra-btn dra-btn-indigo" ref={trigger} type="button"
            onClick={() => setCitation({ material_id: material.id, anchor })}>
            回读来源
          </button>
        </>
      ) : <p>此材料暂无可回读的锚点。</p>}
      {citation && (
        <div className="fd-shell dra-source-shell">
          <DiagnosisSourceReader project={project} citation={citation}
            onRead={setCitation}
            onClose={() => { setCitation(null); requestAnimationFrame(() => trigger.current?.focus()); }} />
        </div>
      )}
    </>
  );
}
