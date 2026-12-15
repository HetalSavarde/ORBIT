# Interface Contracts

## 1. Why contracts come first

Four interfaces allow the UI, runner, sample target, and contributors to work independently. They are defined before feature implementation. Changes require lead approval and an entry in the decision log.

The specification establishes the contract boundaries below. Detailed field-level schemas should be maintained in the implementation alongside their validators; this document does not invent fields that have not yet been finalized.

## 2. Target description: `orbit.yaml`

The target description is the common interface for the built-in sample system and BYO Compose projects.

It describes:

- Services that ORBIT is allowed to observe or fault.
- Dependency edges between services.
- The target entrypoint.
- The load profile.

The file must be validated against a JSON Schema. Invalid configuration must fail with a readable error. ORBIT may only fault services explicitly listed in the validated target description.

## 3. Scenario YAML

Guided scenarios are defined in YAML and follow:

**Predict → Break → Observe → Understand → Fix**

A scenario describes the prediction question, fault, lesson text, and resilience fix to test. Adding a scenario should not require application-code changes. Scenario files are validated against a schema.

The five v0.1 scenarios are Slow Database, Database Crash, Cache Failure, Traffic Spike, and Retry Storm.

## 4. WebSocket stream

The UI receives live metrics over a WebSocket once per second. A stream abstraction is shared by live experiments and replay mode, so the UI can render either a running experiment or a saved run consistently.

The exact message schema is a frozen contract and should be documented in a dedicated schema file when implementation begins. Do not add speculative message fields here.

## 5. REST API surface

The specified endpoints are:

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/experiments` | Start an experiment |
| `POST` | `/experiments/{id}/stop` | Stop an active experiment |
| `POST` | `/reset` | Restore/reset ORBIT-managed experiment state |
| `GET` | `/runs` | List saved runs |
| `GET` | `/runs/{id}` | Read a saved run |
| `GET` | `/runs/{id}/export` | Export a run as JSON |
| `GET` | `/compare?a={id}&b={id}` | Compare two saved runs |
| `GET` | `/scenarios` | List available scenarios |
| `POST` | `/targets/validate` | Validate a target description |

The exact request and response models should be maintained with the API implementation and treated as a versioned team contract.

## 6. Sample API surface

The sample API exposes:

- Order endpoints.
- `GET /health`.
- `GET /metrics`, including per-dependency latency and error counts.
- `POST /admin/config` for runtime resilience toggles.

The runtime toggles include timeout, retry limit, retry backoff with jitter, circuit breaker, Redis fail-open fallback, and load shedding (maximum in-flight requests).

## 7. Fault-control boundary

The reusable Docker-control service consumes an explicit map from validated
ORBIT service names to exact Docker container names or full IDs. Snapshot data
is serializable, but the runner must persist it before applying a fault. A
fault controller receives the experiment run ID and owns one bounded fault
lease at a time. This package does not define the runner's event schema or
storage format; coordinate those fields with the runner and persistence owners
before wiring the service into an experiment lifecycle.

## 8. Change control

A change to `orbit.yaml`, scenario YAML, WebSocket messages, or REST endpoints requires:

1. Lead approval.
2. An update to the relevant schema and documentation.
3. An entry in the decision log.
4. Tests for validation and compatibility.
