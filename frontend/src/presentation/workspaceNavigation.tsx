import type { MouseEventHandler } from "react";
import type { Language } from "../i18n";
import "./workspaceNavigation.css";

export function WorkspaceNavigation({ active, language = "zh", onBrand }: {
  active: "fieldwork" | "research";
  language?: Language;
  onBrand?: MouseEventHandler<HTMLAnchorElement>;
}) {
  return <div className="dra-workspace-nav">
    <a className="dra-workspace-brand" href="/" aria-label="DRA" onClick={onBrand}>
      <span className="dra-workspace-mark" aria-hidden="true" />
      <strong>DRA</strong>
    </a>
    <nav aria-label={language === "zh" ? "切换工作空间" : "Switch workspace"}>
      <a href="/fieldwork" aria-current={active === "fieldwork" ? "page" : undefined}>
        {language === "zh" ? "业务工作台" : "Fieldwork"}
      </a>
      <a href="/" aria-current={active === "research" ? "page" : undefined}>
        {language === "zh" ? "决策研究" : "Research"}
      </a>
    </nav>
  </div>;
}
