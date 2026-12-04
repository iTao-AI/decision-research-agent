import { StrictMode } from "react";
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
if (isDiagnosis) document.title = "DRA Fieldwork · 业务诊断与机会评估";
if (isFieldwork) document.title = "DRA Fieldwork · 现场服务助手";

createRoot(root).render(
  <StrictMode>
    {isDiagnosis ? <DiagnosisWorkspace /> : isFieldwork ? <Fieldwork /> : <App />}
  </StrictMode>
);
