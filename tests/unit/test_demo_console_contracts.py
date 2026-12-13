import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "README.md"
README_CN = ROOT / "README_CN.md"
CHANGELOG = ROOT / "CHANGELOG.md"
DOCS_INDEX = ROOT / "docs" / "README.md"
DESIGN = ROOT / "DESIGN.md"
OPERATIONS = ROOT / "docs" / "demo-console.md"
APP = ROOT / "frontend" / "src" / "App.tsx"
PRESENTATION_ROOT = ROOT / "frontend" / "src" / "presentation"
WORKSPACE = ROOT / "frontend" / "src" / "ResearchWorkspace.tsx"
API_CLIENT = ROOT / "frontend" / "src" / "apiClient.ts"
LIVE_RUN = ROOT / "frontend" / "src" / "useLiveRun.ts"
MODULE_SPECIFIER = re.compile(
    r'(?:\bfrom\s+|\bimport\s*(?:\(\s*)?|\brequire\s*\(\s*)["\']([^"\']+)["\']'
)
AGENT_FRAMEWORKS = ("langchain", "langgraph", "deepagents", "langsmith")
BACKEND_ROOTS = (ROOT / "api", ROOT / "backend")


_DRA_ARCHIVES = {
    "README.md": "docs/reference/runtime-and-verification.md",
    "README_CN.md": "docs/reference/runtime-and-verification-cn.md",
}


def _read(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if path.parent == ROOT and path.name in _DRA_ARCHIVES:
        arch = _DRA_ARCHIVES[path.name]
        assert arch in text
        text = text + "\n" + (ROOT / arch).read_text(encoding="utf-8")
    return text


def _public_contract() -> str:
    return re.sub(r"\s+", " ", f"{_read(DESIGN)}\n{_read(OPERATIONS)}")


def _production_typescript_sources(source_root: Path) -> list[Path]:
    sources = set(source_root.rglob("*.ts")) | set(source_root.rglob("*.tsx"))
    return sorted(
        source
        for source in sources
        if ".test." not in source.name
        and not {"test", "tests", "__tests__"}.intersection(
            source.relative_to(source_root).parts
        )
    )


def _forbidden_module_specifiers(source: Path, source_text: str) -> list[str]:
    forbidden: list[str] = []
    for specifier in MODULE_SPECIFIER.findall(source_text):
        normalized = specifier.lower()
        segments = {segment for segment in normalized.split("/") if segment}
        resolved = (
            (source.parent / specifier).resolve()
            if specifier.startswith((".", "/"))
            else None
        )
        imports_agent_framework = any(
            framework in normalized for framework in AGENT_FRAMEWORKS
        )
        imports_backend = bool({"api", "backend"}.intersection(segments)) or (
            resolved is not None
            and any(resolved.is_relative_to(root.resolve()) for root in BACKEND_ROOTS)
        )
        if imports_agent_framework or imports_backend:
            forbidden.append(specifier)
    return forbidden


def test_static_and_live_run_data_are_mutually_exclusive():
    contract = _public_contract()
    app = _read(APP)

    assert "Static Demo and Live Backend run data are mutually exclusive" in contract
    assert "Showcase views load bundled fixtures without backend calls" in contract
    assert "readShowcaseRoute" in app
    assert "<ShowcaseConsole" in app
    assert "<ResearchWorkspace" in app
    assert "buildStaticConsoleProjection" in app
    assert "useLiveRun(" not in app
    assert "buildStaticConsoleProjection" not in _read(WORKSPACE)


def test_create_intent_is_header_only_session_scoped_and_reconcilable():
    contract = _public_contract()
    client = _read(API_CLIENT)

    assert "Idempotency-Key is header-only and browser-session scoped" in contract
    assert "same key and byte-equivalent request" in contract
    assert "page refresh discards the in-memory reconciliation capability" in contract
    assert '"Idempotency-Key": intent.idempotencyKey' in client
    assert "JSON.stringify(intent.payload)" in client


def test_live_question_contract_is_bounded_exact_and_non_authoritative():
    contract = _public_contract()
    readme = re.sub(r"\s+", " ", _read(README))
    readme_cn = re.sub(r"\s+", " ", _read(README_CN))

    for phrase in (
        "one bounded user-authored research question",
        "Blank research draft, with Evidence research selected",
        "Evidence research explicitly submits `generic-evidence-report`",
        '{questions: [{question_id: "q1", text: query}]}',
        "4096 UTF-8 bytes",
        "does not trim, normalize, translate, case-fold, or rewrite it",
        "browser-session-only",
        "same key and byte-equivalent request, including the exact submitted question, selected profile, and deeply frozen scope",
        "service-owned status and result authority",
        "stable `v0.1.8` remains unchanged",
    ):
        assert phrase in contract

    assert "one bounded user-authored research question" in readme
    assert "defaults to Evidence research (`generic-evidence-report@1`)" in readme
    assert "General research remains available" in readme
    assert "4096 UTF-8 bytes" in readme
    assert "一个有界的用户自定义研究问题" in readme_cn
    assert "默认选择证据研究（`generic-evidence-report@1`）" in readme_cn
    assert "通用研究可选" in readme_cn
    assert "4096 UTF-8 bytes" in readme_cn


def test_known_run_recovery_and_canonical_result_authority_are_explicit():
    contract = _public_contract()
    live_run = _read(LIVE_RUN)
    resume = live_run.split("const resumeObservation", maxsplit=1)[1].split(
        "const startNewRun", maxsplit=1
    )[0]

    assert "known run observation resumes with GET only" in contract
    assert "canonical Markdown artifact comes only from /api/runs/{run_id}/result" in contract
    assert "structured findings come from the separate canonical /api/runs/{run_id}/findings reader" in contract
    assert (
        "terminal non-ready state is an observed run outcome, not a connection failure"
        in contract
    )
    assert "observeRun" in resume
    assert "startRun" not in resume


def test_known_run_reattach_after_refresh_is_exact_health_gated_and_get_only():
    contract = _public_contract()
    readme = re.sub(r"\s+", " ", _read(README))
    readme_cn = re.sub(r"\s+", " ", _read(README_CN))

    for phrase in (
        "A retained known `run_id` can be re-entered after a page refresh",
        "exact syntax `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`",
        "health-gated GET-only observation",
        "Only the loopback connection preference persists in browser storage",
        "A page refresh discards the pending create intent",
    ):
        assert phrase in contract
        assert phrase in readme

    for phrase in (
        "保留的已知 `run_id` 可以在页面刷新后重新输入",
        "精确格式 `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`",
        "经过 health 检查后才允许 GET-only observation",
        "浏览器只保存本地回环服务地址",
        "刷新页面会清除待确认的 create intent",
    ):
        assert phrase in readme_cn


def test_failure_cause_availability_states_remain_distinct():
    contract = _public_contract()

    assert "failure-cause property absent means unsupported" in contract
    assert "failure-cause null means not applicable" in contract
    assert "failure-cause not_observed means no cause was observed" in contract
    assert "failure-cause observed renders only its bounded public projection" in contract


def test_shared_discovery_publishes_console_live_authority_closure():
    readme = re.sub(r"\s+", " ", _read(README))
    readme_cn = re.sub(r"\s+", " ", _read(README_CN))
    changelog = re.sub(r"\s+", " ", _read(CHANGELOG))
    docs_index = re.sub(r"\s+", " ", _read(DOCS_INDEX))
    unreleased, historical = changelog.split("## [0.1.3]", maxsplit=1)

    assert "renders only real service-owned state" in readme
    assert "same key and byte-equivalent request" in readme
    assert "observation resume is GET-only" in readme
    assert "does not own review, verification, publication, or delivery authority" in readme

    assert "只渲染真实的 service-owned state" in readme_cn
    assert "same key 和 byte-equivalent request" in readme_cn
    assert "observation resume 仅使用 GET" in readme_cn
    assert "不拥有 review、verification、publication 或 delivery authority" in readme_cn

    assert "### Console live authority closure" in unreleased
    assert "same key and byte-equivalent request" in unreleased
    assert "GET-only observation resume" in unreleased
    assert "does not claim durable browser intent" in unreleased
    assert "Console live authority closure" not in historical

    assert "[Demo Console](demo-console.md)" in docs_index
    assert (
        "[Console Live Authority Closure design]"
        "(superpowers/specs/2026-07-16-console-live-authority-closure-design.md)"
        in docs_index
    )
    assert (
        "[implementation plan]"
        "(superpowers/plans/2026-07-16-console-live-authority-closure-implementation.md)"
        in docs_index
    )


def test_console_security_authority_and_nonclaims_are_public():
    contract = _public_contract()

    assert "loopback-only" in contract
    assert "does not accept or store API credentials" in contract
    assert "does not own review or verification authority" in contract
    assert "does not prove durable browser intent" in contract
    assert "does not prove production deployment" in contract
    assert "does not prove exactly-once execution" in contract
    assert "does not prove live-provider quality" in contract


def test_console_documents_runtime_access_without_becoming_auth_authority():
    contract = _public_contract()

    assert "CORS and Origin checks are not authentication" in contract
    assert "direct peer and literal Host must both be loopback" in contract
    assert "WebSocket credentials are header-only" in contract
    assert "query credentials are rejected" in contract
    assert "Use the first-party Tool Client" in contract


def test_frontend_implementation_does_not_import_runtime_or_backend_modules():
    for source in _production_typescript_sources(ROOT / "frontend" / "src"):
        assert _forbidden_module_specifiers(source, _read(source)) == []


def test_forbidden_import_audit_handles_real_import_forms():
    source = ROOT / "frontend" / "src" / "nested" / "consumer.tsx"
    cases = {
        "@langchain/core": 'import "@langchain/core";',
        "langgraph/prebuilt": 'import graph from "langgraph/prebuilt";',
        "deepagents": 'const agents = import("deepagents");',
        "langsmith": 'export { Client } from "langsmith";',
        "../../../api/server": 'import "../../../api/server";',
        "../../../backend/runtime": 'const runtime = import("../../../backend/runtime");',
    }

    for specifier, source_text in cases.items():
        assert specifier in _forbidden_module_specifiers(source, source_text)

    assert _forbidden_module_specifiers(source, 'import api from "../apiClient";') == []


def test_production_typescript_source_discovery_is_recursive(tmp_path: Path):
    nested_source = tmp_path / "nested" / "consumer.tsx"
    nested_source.parent.mkdir()
    nested_source.write_text("export {};", encoding="utf-8")
    test_source = tmp_path / "nested" / "consumer.test.ts"
    test_source.write_text("export {};", encoding="utf-8")

    discovered = _production_typescript_sources(tmp_path)

    assert nested_source in discovered
    assert test_source not in discovered


def test_frontend_presentation_families_have_direct_owners():
    app = _read(APP)
    expected_modules = {
        "stageRail.tsx": (
            r"\bfunction StageRail\b",
            r"\btype StageKey\b",
            r"\bconst stageKeys\b",
            r"\bconst stageScreens\b",
            r"\bfunction initialScreenForShowcase\b",
        ),
        "showcaseWorkspace.tsx": (
            r"\bexport type ShowcaseState\b",
            r"\bfunction ShowcaseWorkspace\b",
            r"\bfunction LiveObservationSurface\b",
            r"\bfunction OverviewShowcase\b",
            r"\bfunction EvidenceShowcase\b",
            r"\bfunction BlockedShowcase\b",
            r"\bfunction diagnosticFailureCause\b",
            r"\bfunction diagnosticDisposition\b",
        ),
        "judgmentSidebar.tsx": (
            r"\bfunction JudgmentSidebar\b",
            r"\bfunction LiveJudgmentSidebar\b",
            r"\bfunction JudgmentRow\b",
            r"\bconst authorityBadges\b",
        ),
        "technicalScreens.tsx": (
            r"\bfunction Metric\b",
            r"\bfunction CommandCenter\b",
            r"\bfunction RunLifecycle\b",
            r"\bfunction EvidenceLedger\b",
            r"\bfunction ReviewVerification\b",
            r"\bfunction CanonicalResult\b",
            r"\bfunction ArchitectureMode\b",
        ),
        "observation.tsx": (
            r"\bfunction ObservationSection\b",
            r"\bfunction ObservationValue\b",
            r"\bfunction observationLabel\b",
            r"\bfunction KeyValueList\b",
            r"\bfunction countSummary\b",
            r"\bfunction buildScreenSummary\b",
        ),
        "liveErrorCard.tsx": (r"\bfunction LiveErrorCard\b",),
    }

    assert set(path.name for path in PRESENTATION_ROOT.glob("*.tsx")) >= set(expected_modules)
    assert not (PRESENTATION_ROOT / "index.ts").exists()
    assert not (PRESENTATION_ROOT / "index.tsx").exists()
    assert len(app.splitlines()) <= 500

    for module_name, declarations in expected_modules.items():
        module_text = _read(PRESENTATION_ROOT / module_name)
        assert len(module_text.splitlines()) <= 450
        for declaration in declarations:
            assert re.search(declaration, module_text), (module_name, declaration)
            assert not re.search(declaration, app), (module_name, declaration)

    assert "export type { ShowcaseState } from \"./presentation/showcaseWorkspace\";" in app
    for required in ("readShowcaseRoute", "buildStaticConsoleProjection"):
        assert required in app
    workspace = _read(WORKSPACE)
    for required in ("useLiveRun", "WorkspaceDraft", "WorkspaceReport", "WorkspaceTaskDetails"):
        assert required in workspace
