import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";
import Fieldwork from "./fieldwork/Fieldwork";
import { DiagnosisWorkspace } from "./fieldwork/DiagnosisWorkspace";
import "./styles.css";
import "./workspace.css";
import "./workspaceHome.css";
import "./workspacePaper.css";
import "./workspaceJourneyStatus.css";
import "./workspaceReading.css";

const root = document.getElementById("root");

if (!root) {
  throw new Error("Root element #root was not found.");
}

const isDiagnosis = /^\/fieldwork\/diagnosis\/?$/.test(window.location.pathname);
const isFieldwork = /^\/fieldwork\/?$/.test(window.location.pathname);
const isDesk = /^\/desk\/?$/.test(window.location.pathname);
const isLiveDesk = isDesk && new URLSearchParams(window.location.search).get("view") === "local";
const DeskApp = lazy(() => import("./desk/DeskApp"));
const LiveUnifiedWorkspace = lazy(() => import("./desk/live/LiveUnifiedWorkspace"));
if (isDiagnosis) document.title = "DRA Fieldwork · 业务诊断与机会评估";
if (isFieldwork) document.title = "DRA Fieldwork · 现场服务助手";
if (isDesk) document.title = "DRA · AI Native 价值共创与演进案头";
if (isLiveDesk) document.title = "DRA · 本地业务发现与诊断案头";
if (isDesk) document.documentElement.lang = "zh-CN";

createRoot(root).render(
  <StrictMode>
    {isDesk
      ? <Suspense fallback={<p role="status">正在加载案头…</p>}>
          {isLiveDesk ? <LiveUnifiedWorkspace /> : <DeskApp />}
        </Suspense>
      : isDiagnosis ? <DiagnosisWorkspace /> : isFieldwork ? <Fieldwork /> : <App />}
  </StrictMode>
);
