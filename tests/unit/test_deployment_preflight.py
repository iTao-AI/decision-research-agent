from pathlib import Path
import inspect

from packaging.requirements import Requirement
import yaml


PROJECT_ROOT = Path(__file__).parents[2]


def _requirements_by_name(path: Path) -> dict[str, Requirement]:
    requirements: dict[str, Requirement] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        requirement = Requirement(line)
        requirements[requirement.name] = requirement
    return requirements


def test_official_deepseek_integration_is_declared_and_pinned():
    declared = _requirements_by_name(PROJECT_ROOT / "requirements.txt")
    locked = _requirements_by_name(PROJECT_ROOT / "constraints.txt")

    assert "langchain-deepseek" in declared
    assert ">=1.1.0" in str(declared["langchain-deepseek"].specifier)
    assert str(locked["langchain-deepseek"].specifier) == "==1.1.0"


def test_verified_constraints_are_used_by_docker_and_ci():
    constraints = (PROJECT_ROOT / "constraints.txt").read_text(encoding="utf-8")
    dockerfile = (PROJECT_ROOT / "Dockerfile.backend").read_text(encoding="utf-8")
    ci = (PROJECT_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")

    assert "deepagents==0.6.11" in constraints
    assert "langgraph==1.2.6" in constraints
    assert "langsmith==0.8.18" in constraints
    assert "COPY requirements.txt constraints.txt ./" in dockerfile
    assert "python -m pip install --no-cache-dir --default-timeout=60 --retries=5 --upgrade pip" in dockerfile
    assert "--no-deps --no-cache-dir --default-timeout=60 --retries=5" in dockerfile
    assert "for i in $(seq 1 3)" in dockerfile
    assert "-r constraints.txt" in dockerfile
    assert "pip install --no-deps -r constraints.txt" in ci


def test_dependency_compatibility_gate_runs_in_image_and_python_ci_lanes():
    constraints = (PROJECT_ROOT / "constraints.txt").read_text(encoding="utf-8")
    dockerfile = (PROJECT_ROOT / "Dockerfile.backend").read_text(encoding="utf-8")
    ci = (PROJECT_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")

    assert constraints.splitlines().count("greenlet==3.5.4") == 1
    checker_copy = "COPY scripts/check_dependency_compatibility.py scripts/check_dependency_compatibility.py"
    checker_run = "python scripts/check_dependency_compatibility.py"
    dependency_install = "-r constraints.txt"
    selective_scripts_copy = "COPY scripts/ scripts/"
    assert checker_copy in dockerfile
    assert dockerfile.index(checker_copy) < dockerfile.index(dependency_install)
    assert dockerfile.index(dependency_install) < dockerfile.index(checker_run)
    assert dockerfile.index(checker_run) < dockerfile.index(selective_scripts_copy)
    jobs = yaml.safe_load(ci)["jobs"]
    for lane in ("backend", "container", "observability"):
        commands = "\n".join(step.get("run", "") for step in jobs[lane]["steps"])
        assert commands.index(dependency_install) < commands.index(checker_run)
    assert ci.count("import greenlet, sqlalchemy, langchain_community, langchain_classic") == 2


def test_backend_image_packages_durable_hitl_gate_report():
    dockerfile = (PROJECT_ROOT / "Dockerfile.backend").read_text(encoding="utf-8")
    dockerignore = (PROJECT_ROOT / ".dockerignore").read_text(encoding="utf-8")
    ignore_rules = dockerignore.splitlines()
    required_ignore_rules = [
        "docs/*",
        "!docs/evidence/",
        "docs/evidence/*",
        "!docs/evidence/durable-hitl-gate-report.json",
    ]

    assert all(rule in ignore_rules for rule in required_ignore_rules)
    rule_positions = [ignore_rules.index(rule) for rule in required_ignore_rules]

    assert rule_positions == sorted(rule_positions)
    for copied_directory in (
        "agent",
        "api",
        "prompt",
        "skills",
        "tools",
        "utils",
        "scripts",
    ):
        assert f"{copied_directory}/" not in ignore_rules
    assert (
        "COPY docs/evidence/durable-hitl-gate-report.json "
        "docs/evidence/durable-hitl-gate-report.json"
    ) in dockerfile
    assert "DURABLE_HITL_GATE_REPORT" not in dockerfile


def test_deepagents_compatibility_baseline_exposes_selected_capability_surface():
    from deepagents import create_deep_agent

    parameters = inspect.signature(create_deep_agent).parameters

    assert "skills" in parameters
    assert "subagents" in parameters
    assert "interrupt_on" in parameters
    assert "profile" not in parameters


def test_python_version_constraints_match_supported_dependency_sets():
    constraints = (PROJECT_ROOT / "constraints.txt").read_text(encoding="utf-8")
    requirements_text = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")
    requirements = {
        package: [
            Requirement(line.split("#", 1)[0].strip())
            for line in requirements_text.splitlines()
            if line.startswith(package)
        ]
        for package in ("ragflow-sdk", "pytest")
    }

    def active_versions(package: str, python_version: str) -> list[str]:
        return [
            str(requirement.specifier)
            for requirement in requirements[package]
            if requirement.marker
            and requirement.marker.evaluate({"python_version": python_version})
        ]

    assert active_versions("ragflow-sdk", "3.11") == [">=0.13.0"]
    assert active_versions("ragflow-sdk", "3.12") == [">=0.26.0"]
    assert active_versions("ragflow-sdk", "3.13") == [">=0.26.0"]
    assert active_versions("pytest", "3.11") == [">=9.0.3"]
    assert active_versions("pytest", "3.12") == [">=9.0.3"]
    assert active_versions("pytest", "3.13") == [">=9.0.3"]
    assert "ragflow-sdk==0.13.0" in constraints
    assert "pytest==9.0.3" in constraints


def test_backend_data_and_output_use_named_volumes():
    compose = yaml.safe_load((PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))

    assert "backend_data:/app/data" in compose["services"]["backend"]["volumes"]
    assert "backend_output:/app/output" in compose["services"]["backend"]["volumes"]
    assert "backend_data" in compose["volumes"]
    assert "backend_output" in compose["volumes"]
