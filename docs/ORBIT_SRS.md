# ORBIT: Software Requirements and Architecture Specification

## 1. Introduction

ORBIT is an open-source resilience lab. It injects real faults into a running multi-service system, shows how the failure spreads, and lets the user apply a fix and rerun the same experiment to measure the improvement.

**Purpose.** This document specifies what ORBIT must do and records the structural decisions behind its design, so the lead, the co-lead and contributors work from one source of truth.

**Scope.** ORBIT v0.1 (the MVP) covers a built-in sample system, six fault types, a live service graph, an experiment runner with run comparison, five guided scenarios, a mode for the user's own Docker Compose projects, and a simple installation. Items deliberately left out are listed in section 12.

**Audience.** The lead, the co-lead, contributors (including first-time contributors) and reviewers.

**Team and timeline.** One lead, one co-lead and four members. The target is a working MVP in 3 to 4 months. The leads build the core (runner, safety, injectors, BYO); members take isolated tracks (UI, scenarios, tests, documentation, example stacks). Work is assigned directly by the leads.

### Definitions

| Term | Meaning |
|---|---|
| Target | Any system ORBIT can break, described by an `orbit.yaml` file. The sample system is the first target. |
| BYO | "Bring your own": running ORBIT against the user's own Docker Compose project. |
| Fault | A deliberate, reversible disturbance: crash, latency, dropped connections, traffic spike, CPU limit or memory limit. |
| Experiment (run) | One timed execution: baseline, fault, recovery. Saved with its metrics and events. |
| Scenario | A guided experiment defined in YAML: prediction question, fault, lesson text and the fix to test. |
| Toggle | A runtime resilience setting on the sample API (timeout, retry limit, circuit breaker and others). |
| Degraded | A service whose latency, error rate or availability crosses the thresholds in section 7. |
| Cascade timeline | The order and timing in which services become degraded after a fault starts. |
| Replay | Viewing a saved run in the UI without running any containers. |

## 2. Product overview

ORBIT lets people see how distributed systems fail before a real outage teaches them, on their own projects, without production-grade chaos tooling.

**Problem.** Failures cascade in non-obvious ways: a slow database exhausts API workers, retries amplify load, and a cache failure floods the database. Professional chaos-engineering tools target production teams. Students and small teams have few safe ways to watch these failures and confirm a fix works.

**Solution.** ORBIT runs a real multi-service system in Docker, injects real faults, and draws a live service graph showing how and in what order the failure spreads. The user then applies a fix and reruns the same experiment for a measured before/after comparison. Guided scenarios follow Predict, Break, Observe, Understand, Fix.

### Users

| User | Goal |
|---|---|
| Student | Learn failure patterns through guided scenarios |
| Small-team developer | Test their own Compose stack and verify a fix |
| Contributor | Add scenarios, UI, tests, docs or example stacks |

**Operating environment.** ORBIT runs locally on Windows, macOS or Linux with Docker (Docker Desktop on Windows and macOS). It is a command-line tool that serves a local web interface.

### Constraints

- Faults must be reversible and must never delete the user's containers, volumes, images or Compose files.
- No dependency on OS-level network tools on the host, because they fail on Windows and macOS.
- The MVP is local-first; hosted multi-user operation is out of scope (section 10).

### Assumptions

- Users have Docker installed and are comfortable running a short install.
- BYO targets expose an HTTP entrypoint reachable from the host and are used with development or test data only.
- The four validation spikes in section 12 confirm that the stack boots, sidecar and proxy network faults work, and host-side Docker control works on all three operating systems.

## 3. System architecture

ORBIT is a control layer that injects faults into a separate target system and measures what happens. The target is described by an `orbit.yaml` file, so the sample system and a user's own project use the same code path.

```
Browser UI (React): graph, charts, fault buttons
        | REST + WebSocket
ORBIT control: CLI on the host, FastAPI
  Experiment runner | Load generator | Fault injectors | Metrics collector | SQLite results
        | HTTP load        | Toxiproxy REST + Docker SDK        | stats and probes
Target system
  api (FastAPI) -> Toxiproxy -> postgres (orders)
  api (FastAPI) -> redis (cache only)
```

Docker SDK: stop, pause, CPU and memory limits on any target container. In BYO mode a netem sidecar replaces Toxiproxy for network faults.

### Components

| Component | Responsibility |
|---|---|
| Browser UI | Scenario picker, fault buttons, live graph, charts, timeline, run comparison and replay |
| Experiment runner | Runs the state machine, applies toggles, saves runs |
| Fault injectors | Crash, latency, dropped connections, CPU and memory limits, all reversible |
| Load generator | Steady and spike traffic against the target entrypoint |
| Metrics collector | One sample per service per second from Docker stats, probes and the API's `/metrics` |
| SQLite | Runs, events, metrics and pre-experiment snapshots |
| Target system | API, PostgreSQL, Redis (cache) and Toxiproxy; in BYO mode, the user's stack |

### Data flow of one experiment

1. The user picks a scenario (or a custom fault) in the UI, which calls the REST API.
2. The runner snapshots target state, applies the scenario's toggles and starts the load generator.
3. After a baseline period the injector applies the fault for its set duration.
4. The collector streams one-second samples to the browser over the WebSocket and into memory.
5. The fault is removed, recovery is observed, and the snapshot is restored.
6. Events and metrics are written to SQLite; the run can now be compared with another run or replayed.

## 4. Functional requirements

ORBIT must satisfy the 27 requirements below; each ID is referenced by tests and pull requests.

### Sample system

| ID | Requirement |
|---|---|
| FR-1 | The sample system runs as four containers: API, PostgreSQL, Redis (cache only) and Toxiproxy. |
| FR-2 | The API exposes order endpoints, `/health`, a `/metrics` endpoint with per-dependency latency and error counts, and `POST /admin/config` for toggles. |
| FR-3 | Toggles take effect at runtime without a redeploy: timeout, retry limit, retry backoff with jitter, circuit breaker, Redis fail-open fallback and load shedding (maximum in-flight requests). |
| FR-4 | The API must fail realistically: sync endpoints with a capped threadpool and a fixed database connection pool, so a slow database exhausts the pool and raises API latency. |

### Fault injection

| ID | Requirement |
|---|---|
| FR-5 | Service crash: stop or pause a container, then start or unpause it. |
| FR-6 | Network latency: a Toxiproxy latency toxic (sample system) or a netem sidecar (BYO). |
| FR-7 | Dropped connections: a Toxiproxy reset or disabled proxy, or sidecar packet loss. |
| FR-8 | Traffic spike: the load generator raises its request rate on a defined profile. |
| FR-9 | CPU limit and memory limit: change container resource limits, then restore them. |
| FR-10 | Every fault has a mandatory duration with a hard maximum, and is removed automatically when it ends. |

### Load and metrics

| ID | Requirement |
|---|---|
| FR-11 | An asyncio and httpx load generator sends requests at a configured rate and supports sudden spikes. |
| FR-12 | The collector samples every service once per second: p50/p95 latency, error rate, CPU, memory and up/down state. |
| FR-13 | Samples combine streamed Docker stats, health and latency probes, and the API's `/metrics` where available. |

### Experiments

| ID | Requirement |
|---|---|
| FR-14 | The runner executes baseline, fault and recovery phases and saves config snapshot, events and metrics for each run. |
| FR-15 | The system computes a cascade timeline: the time each service first becomes degraded after fault start. |
| FR-16 | Any two saved runs can be compared on a time axis aligned to fault start, with summary metrics (section 7). |
| FR-17 | Saved runs can be exported as JSON and viewed in replay mode. |

### Scenarios and interface

| ID | Requirement |
|---|---|
| FR-18 | Five guided scenarios are defined in YAML and run through Predict, Break, Observe, Understand, Fix. |
| FR-19 | Adding a scenario requires no code change. |
| FR-20 | The web UI provides a scenario picker, fault buttons, a live React Flow graph that changes colour as services degrade, Recharts charts, a failure timeline and a run comparison view. |
| FR-21 | The UI receives metrics over one WebSocket every second, through a stream abstraction shared by live and replay modes. |
| FR-22 | The `orbit` command provides `up` (start server and open the UI), `run <scenario>` (headless) and `reset` (kill switch). |

### BYO mode and chaos mode

| ID | Requirement |
|---|---|
| FR-23 | The user can load their own Docker Compose project through an `orbit.yaml` file describing services, edges, entrypoint and load profile. |
| FR-24 | ORBIT validates `orbit.yaml` and only faults services listed in it. |
| FR-25 | Network faults on BYO targets require no change to the user's application or Compose file. |
| FR-26 | At least two external stacks (for example Django with MySQL, plus one more) run an experiment and recover fully. |
| FR-27 | Optional chaos mode picks random allowed faults on allowed targets at an interval, each bounded in time, and stops after a configured period. Built after the guided scenarios. |

## 5. Non-functional and safety requirements

The central promise is that ORBIT never permanently breaks a user's system: every fault is reversible, bounded in time and cleaned up even if ORBIT itself crashes.

### Safety

| ID | Requirement |
|---|---|
| SR-1 | Only reversible faults are used. ORBIT never deletes containers, volumes or images and never edits the user's Compose file. Generated files live in ORBIT's own directory. |
| SR-2 | Before any fault, ORBIT records each target container's original state (running or stopped, CPU and memory limits, attached networks) and stores the snapshot in SQLite before injecting. |
| SR-3 | Cleanup runs in a `finally` block, on shutdown, and on `POST /reset` and `orbit reset`, restoring the snapshot exactly. Cleanup is safe to run more than once. |
| SR-4 | Everything ORBIT creates or modifies is labelled `orbit.managed=true` with an `orbit.run_id`. On startup ORBIT finds leftovers and restores them. |
| SR-5 | Every fault has a timer and a hard maximum duration. |
| SR-6 | Only services listed in `orbit.yaml` can be faulted. One fault runs at a time in the MVP. |
| SR-7 | Crashes use `docker stop` with a grace period or `pause`, not `kill`, to lower the risk of data corruption. The UI warns before a database is stopped and recommends development data only. |
| SR-8 | A dry-run mode reports what ORBIT would do without doing it. |
| SR-9 | ORBIT refuses to run against a remote Docker host. |

### Non-functional

| ID | Requirement |
|---|---|
| NFR-1 | Cross-platform: Windows (Docker Desktop with WSL2), macOS and Linux. CI runs on Linux; a `make smoke` script is run manually on the other two. |
| NFR-2 | Installation takes one command; starting the lab takes one more. |
| NFR-3 | The UI shows metrics at one-second granularity with no visible lag on a normal laptop. |
| NFR-4 | The control server binds to `127.0.0.1` only, because Docker access is equivalent to root on the host. |
| NFR-5 | Scenario and `orbit.yaml` files are validated against a schema; invalid files fail with a readable message. |
| NFR-6 | Core logic (degraded rule, comparison, schema validation, state machine) has automated pytest tests; CI runs them on every push. |
| NFR-7 | The repository uses LF line endings (`.gitattributes`) so shell scripts work in containers on Windows. |
| NFR-8 | The project is open source under a permissive licence (MIT or Apache-2.0) with contribution guidelines and a code of conduct. |

## 6. Interface specifications

Four contracts keep the team's work independent: `orbit.yaml`, the scenario file, the WebSocket message and the REST endpoints. Changes to any of them need lead approval and an entry in the decision log. Machine-readable schemas live in `schemas/`.

### 6.1 orbit.yaml (target description)

```yaml
name: sample-shop
compose_file: docker-compose.yml
entrypoint: http://localhost:8000
services:
  api: {role: web, health: http://localhost:8000/health}
  postgres: {role: db, port: 5432}
  redis: {role: cache, port: 6379}
edges:
  - {from: api, to: postgres}
  - {from: api, to: redis}
load: {method: GET, paths: [/orders, /products], rps: 20}
```

The sample system ships its own `orbit.yaml`; BYO users write one for their stack. The entrypoint must be reachable from the host through a published port.

### 6.2 Scenario file

Each scenario is one YAML file with these fields. Exact field names are fixed in the schema committed under `schemas/`.

| Field | Purpose |
|---|---|
| `id`, `title`, `source` | Identity and the cited documented failure pattern |
| `setup` | Toggle values and load profile before the fault |
| `prediction` | The Predict question and its answer options |
| `fault` | Fault type, target service, parameters and duration |
| `lesson` | The Understand text shown after observation |
| `fix` | The toggle changes to apply before the rerun |

### 6.3 WebSocket message (one per service per second)

```json
{"t": 42, "service": "api", "p50_ms": 38, "p95_ms": 910, "error_rate": 0.12,
 "cpu": 71.5, "mem_mb": 210, "up": true}
```

Experiment state changes and fault events are sent as separate typed messages on the same socket. `ui/public/mock-metrics.json` lets UI contributors work with no backend.

### 6.4 REST endpoints

| Endpoint | Purpose |
|---|---|
| `POST /experiments` | Start an experiment from a scenario or a custom fault |
| `POST /experiments/{id}/stop` | Stop the running experiment and clean up |
| `POST /reset` | Restore everything to the pre-experiment snapshot |
| `GET /runs`, `GET /runs/{id}` | List and fetch saved runs |
| `GET /runs/{id}/export` | Export a run as JSON for replay |
| `GET /compare?a={id}&b={id}` | Compare two runs |
| `GET /scenarios` | List available scenarios |
| `POST /targets/validate` | Validate an `orbit.yaml` |

## 7. Data model and experiment lifecycle

Every experiment is a state machine whose results are stored as data, so any two runs can be compared and any run can be replayed.

### Experiment states

1. **IDLE**: no experiment running.
2. **PREPARE**: snapshot target state, apply scenario toggles and start the load generator.
3. **BASELINE**: measure normal behaviour; these numbers define "degraded" for this run.
4. **FAULT**: inject the fault for its configured duration.
5. **RECOVERY**: remove the fault and wait until services are healthy or a timeout passes.
6. **DONE**: restore the snapshot, stop the load generator and save the run.

Any error moves the run to **FAILED**, which still runs the same cleanup as DONE.

### Storage (SQLite)

| Table | Contents |
|---|---|
| `runs` | Run id, scenario id, target name, config snapshot (JSON), start time, status |
| `events` | Run id, time, event type (phase change, fault applied, fault removed, service degraded), payload |
| `metrics` | Run id, time, service, p50, p95, error rate, CPU, memory, up |
| `snapshots` | Run id and the pre-experiment container state used for restore |

Metrics are held in an in-memory ring buffer during a run and written to SQLite when it ends.

**Degraded rule.** A service is degraded when its p95 latency exceeds 3 times its baseline p95, or its error rate exceeds 5%, or it is down. The thresholds are configurable, and the defaults are starting values to tune during testing.

**Cascade timeline.** For each service, the time from fault start to its first degraded sample. The ordered list is the failure's spread.

**Run comparison.** Two runs are aligned on seconds since fault start. Summary metrics: peak p95 latency, error rate during the fault, time to first degradation, time to recovery and blast radius (number of services that became degraded).

## 8. Guided scenarios and fixes

Five scenarios ship in the MVP, each pairing one fault with one fix the user can apply and rerun. Each cites a documented failure pattern in its `source` field.

| Scenario | Fault | Expected cascade | Fix demonstrated |
|---|---|---|---|
| Slow database | Latency on API to PostgreSQL | Connection pool fills, requests queue, API latency and errors rise | Timeout and a connection-pool limit |
| Database crash | Stop PostgreSQL | API errors on every database call | Circuit breaker with a fallback response |
| Cache failure | Stop Redis | Traffic falls through to PostgreSQL, database load and latency rise | Redis timeout with fail-open, plus a stampede lock |
| Traffic spike | Load generator rate jump | In-flight requests exceed capacity, latency climbs | Load shedding (maximum in-flight requests) |
| Retry storm | Latency on API to PostgreSQL with retries enabled | Retries multiply load on an already slow database | Retry cap with backoff and jitter |

Each scenario follows Predict (the user picks an expected outcome), Break (fault runs), Observe (live graph and timeline), Understand (lesson text), Fix (apply the toggle change and rerun), then shows the before/after comparison.

The background-job queue lesson is not in the MVP; see section 12.

## 9. Technology stack and rationale

| Layer | Technology | Role |
|---|---|---|
| Sample system | FastAPI, PostgreSQL, Redis (cache only) | The system that gets broken |
| Network faults | Toxiproxy (REST API) for the sample system; netem sidecar for BYO | Latency and dropped connections |
| Container control | Docker SDK for Python | Stop, pause, resource limits, stats |
| Control layer | FastAPI | Experiments, faults, results, serves the UI |
| Load generator | Python asyncio and httpx | Steady and spike traffic |
| Results storage | SQLite (SQLAlchemy) | Runs, events, metrics |
| Scenarios | YAML with a JSON schema | Declarative, no code changes |
| Frontend | Vite, React (JavaScript), React Flow, Recharts | Dashboard and graph |
| Live updates | WebSocket (FastAPI) | One-second metric push |
| CLI | Python (Typer) | `orbit up`, `run`, `reset` |
| Quality | pytest, GitHub Actions, ruff, prettier | Tests, CI, style |

**Rationale.**

- Redis is a cache only and there is no job queue: fewer services to build, run and explain, and the five scenarios do not need a queue.
- Toxiproxy for the sample system and a netem sidecar for BYO, because Toxiproxy needs the application's connection host changed, which cannot be done for arbitrary user stacks.
- SQLite for results: one less container, and results data is small and local.
- Vite and plain React: no server rendering is needed and the barrier is lower for beginner contributors. Contributors use JSDoc comments and the shared JSON schemas for WebSocket messages to keep the UI and backend consistent.
- The sample API exposes toggles for timeout, retry limit, retry backoff with jitter, circuit breaker, Redis fail-open and load shedding, because every scenario needs a fix to demonstrate.
- The sample API exposes an instrumented `/metrics` endpoint, giving per-dependency latency and error counts that Docker stats and probes cannot provide.

## 10. Distribution and development process

ORBIT ships local-first as an open-source command-line tool that serves a local web UI, because it controls the user's own Docker and cannot safely run strangers' projects on shared servers.

**Local-first CLI.** Users install the package, run `orbit up`, and the UI opens at `localhost:8080`. The React UI is built to static files and bundled inside the Python package, so users need no Node installation. The CLI runs on the host and talks to Docker directly (named pipe on Windows, socket on Linux and macOS), so the Docker socket is not mounted into a container. A standalone executable is deferred, since Docker is still required and unsigned binaries trigger Windows and macOS warnings.

**Repository.** The GitHub repository is the product: licence, README with demo, `CONTRIBUTING.md`, code of conduct, pull-request template, protected `main` and CI on every push. Scenarios are YAML, which gives beginners a contribution path with no Python or React.

**Development process.** The leads assign work directly to members. Every change is made on a branch and merged through a pull request that needs one approval and passing CI; direct pushes to `main` are blocked for everyone. Contract changes (section 6) additionally need lead approval and an entry in the decision log.

**Documentation.** Landing page, install guide, architecture, `orbit.yaml` reference, scenario authoring guide and BYO guide.

### Scaling path

| Tier | What users get | Cost | When |
|---|---|---|---|
| 1. Local-first | Run ORBIT on their own machine, including BYO | None to host | MVP |
| 2. Hosted replay | A website to explore prerecorded real runs with no install | Static hosting only | After MVP |
| 3. Hosted live sandbox | Break the sample system in the browser | Isolated environment per session, authentication, quotas | Only if demand is proven |

BYO is never hosted: running arbitrary Compose files on shared servers would be remote code execution as a service. Tier 3 would require moving results to PostgreSQL and adding a job queue, which is the point where a queue becomes worth its cost.

## 11. Structural decision log

New decisions are added as one short file each under `docs/decisions/`.

| ID | Decision | Alternative considered | Rationale |
|---|---|---|---|
| D1 | Everything ORBIT breaks is a target described by `orbit.yaml`; the sample system is the first target | Hard-code the sample system, add BYO later | One code path for sample and BYO; BYO becomes a data problem instead of a rewrite |
| D2 | Only reversible, timed, labelled faults, with snapshot and restore | Destructive faults such as removing containers | Students must never permanently break their systems; this also enables a safe chaos mode |
| D3 | Redis is a cache only; no Celery, worker or broker | Keep Celery with a Redis broker, or RQ with a separate Redis | Fewer services for a beginner team; the queue lesson is not needed for the five scenarios |
| D4 | Toxiproxy for the sample system, netem sidecar for BYO | Toxiproxy everywhere; `tc` on the host | Toxiproxy needs connection-host changes; host `tc` fails on Windows and macOS; the sidecar runs inside Docker's Linux VM |
| D5 | SQLite for results | A second PostgreSQL | One less container; small local data |
| D6 | Vite and plain React (JavaScript) | Next.js with TypeScript | No server rendering needed; simpler for beginners |
| D7 | CLI on the host serving a local web UI | ORBIT inside a container with the Docker socket mounted; a standalone executable | No socket mount; simplest install; executable deferred |
| D8 | Sample API uses sync endpoints, a capped threadpool and a fixed connection pool | Fully async endpoints | Async hides pool exhaustion, which is the cascade the product exists to show |
| D9 | Runtime config held in memory on a single API process | Config in Redis | Redis is a fault target; losing config when the cache dies would corrupt the experiment |
| D10 | Degraded is defined relative to the run's own baseline | Fixed absolute thresholds | Works for any BYO target regardless of normal speed |
| D11 | Local-first release; hosted replay later; hosted live sandbox only if demand is proven; BYO never hosted | Hosted multi-user service from the start | Hosting live experiments needs per-user isolation and is a security risk |
| D12 | Contracts (`orbit.yaml`, scenario YAML, WebSocket message, REST endpoints) are fixed before feature work | Define interfaces as code is written | Lets beginners build UI, tests and scenarios in parallel against mock data |
| D13 | Core (runner, safety, injectors, BYO) built by the two leads; beginners take isolated tracks | Spread all work across the team | Keeps risk on experienced people and stops beginners blocking each other |

## 12. Risks, validation spikes and out of scope

Four small spikes run first on every supported operating system, before feature work, because two technical assumptions could change the design.

### Validation spikes

| Spike | Proves | Pass condition | If it fails |
|---|---|---|---|
| A. Stack boots | Compose starts API, PostgreSQL, Redis and Toxiproxy | An order request returns 200 | Fix the sample system first |
| B. Toxiproxy | A latency toxic slows the API's database calls | Latency rises by the toxic's amount and returns to normal when it is removed | Reconsider the proxy placement |
| C. Host-side Docker control | The CLI on the host can pause, unpause, update CPU limits and stream stats | Pausing the API stops it answering; unpausing restores it | Run ORBIT in a container with the socket mounted instead |
| D. netem sidecar | A sidecar sharing the target's network namespace adds latency without changing the target | Latency to the target rises, then returns after removal | BYO network faults fall back to Toxiproxy with documented limits |

### Risks

| Risk | Mitigation |
|---|---|
| BYO mode is the hardest feature and may take longer than planned | Built after the sample system is stable; two external stacks are the acceptance test |
| A fault is left applied after a crash | Snapshot before injection, labels, and startup reconciliation (SR-2 to SR-4) |
| Windows and macOS behave differently from Linux | Spikes on every OS, `make smoke`, LF line endings |
| The sample system does not cascade realistically | Break it by hand before building ORBIT around it (FR-4) |
| Beginner contributions vary in quality | Small tasks, protected `main`, required review and CI |
| Scope creep | Anything outside this document is deferred until after the MVP |

### Out of scope for the MVP

- Background-job queue and worker scenarios (Celery or RQ); revisit as an optional extra.
- Hosted live sandbox and any hosting of BYO targets.
- Multiple simultaneous faults, and chaos mode before the five scenarios are complete.
- Standalone executable builds.
- User accounts, authentication and multi-user features.
