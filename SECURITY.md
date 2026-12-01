# Security Policy

GitHub lists the published stable version and source assets.
[Latest stable release](https://github.com/iTao-AI/decision-research-agent/releases/latest)

The supported local source surface includes the FastAPI backend, Python Tool
Client, Research console and opt-in Fieldwork workbench. The console uses a
loopback backend and does not accept credentials. Required verification
remains provider-free.

## Reporting A Vulnerability

Do not disclose suspected vulnerabilities in public Issues or pull requests.

Use GitHub private vulnerability reporting for this repository. Include the
affected behavior, reproduction steps, expected impact, and any suggested
mitigation.

## Supported Surface

Security reports should concern repository code, dependencies, public API/CLI
contracts, migration and recovery scripts, Docker configuration, or documented
runtime behavior.

API keys must be provided through environment variables. Do not pass API keys on
the command line, commit them to source control, include them in logs, or paste
them into issues, pull requests, release notes, or Agent conversations.

## Secure Local Runtime Security Controls

The source template uses `API_SECRET=` for credential-free loopback-only use;
no sentinel value is accepted. In that mode, the direct peer and literal Host
must both be loopback. Configuring `API_SECRET` requires the matching
`X-API-Key` on protected HTTP and WebSocket requests. CORS and Origin checks
are not authentication, and WebSocket query credentials are rejected.

The source launcher binds `127.0.0.1` with reload disabled. The source and
Compose launchers use Uvicorn warning-level logging so rejected legacy query
credentials are not emitted by info-level WebSocket transport logging. Compose
requires non-empty `API_SECRET`, `MYSQL_ROOT_PASSWORD`, and `MYSQL_PASSWORD`,
and publishes backend/MySQL only on host `127.0.0.1`; the backend's
container-internal `0.0.0.0` listener remains inside the Compose network. The
MySQL root credential value is delivered only to MySQL and the one-shot
bootstrap; the backend explicitly receives an empty `MYSQL_ROOT_PASSWORD`
value. The bootstrap drops and recreates the application account so direct
grants, grant options, granted roles, and default roles are removed, then
establishes an exact schema-scoped SELECT-only principal before backend
startup. The backend attests `CURRENT_USER()` plus exact grants before creating
its pool.

Compose declares bounded backend/MySQL health, drops all backend capabilities,
and enables `no-new-privileges`. The health response proves process/service
identity, not database, provider, model, tool, or research readiness. The
container retains its root UID for compatibility with existing `data` and
`output` volumes; non-root operation has not been delivered. The shared API
key does not supply TLS, caller identity, authorization, or RBAC.

Non-loopback direct use is not a supported hosted deployment. It also requires
operator-owned TLS. Controlled review and Evidence verification retain
independent feature-owned gates. The deterministic proof and required Docker
lane use no live provider, model, or tool request and do not certify hosted or
production security.

Required v0.1.9 evaluation remains provider-free and does not run a provider,
search, `observe-live`, or remote LangSmith tracing. Generic search source
admission accepts canonical public HTTPS URLs before model, monitor, or
Evidence observation, and existing generic researcher and network-search
runtime caps bound tool execution. These controls reduce unbounded or
non-publishable input paths; this release does not certify source truth,
research quality, provider quality, or downstream acceptance.

Fieldwork is an opt-in single-operator service bound to IPv4 loopback.
Its write routes reject foreign origins. A dedicated public Research
deployment receives the reviewed question set and report language through
native keyed run creation. Its public-tool graph provides public web search,
with a separate SQLite store and explicit startup provider configuration.
Use separate operator permissions and private configuration for any
authorized Feishu test table. [Fieldwork authority and evidence](docs/decisions/fieldwork-local-authority.md)

LangSmith traces are privacy-first by default. Keep inputs and outputs hidden
unless a local, low-sensitivity diagnostic task explicitly requires temporary
full trace visibility.

Treat caller-provided request data, model output, tool responses, external
service responses, generated reports, and persisted artifacts as untrusted
input.

## Out Of Scope

- Public bug bounty commitments.
- Hosted service operations outside this repository.
- Hosted console or Fieldwork operations, RBAC, multi-tenant or multi-replica
  deployments.
