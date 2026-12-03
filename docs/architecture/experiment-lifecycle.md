# Experiment Lifecycle

## 1. Purpose

An experiment is one timed execution of a target under a controlled fault. It records a baseline, the fault period, recovery behaviour, metrics, and events so that the run can be replayed or compared with another run.

## 2. State machine

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> PREPARE
    PREPARE --> BASELINE
    BASELINE --> FAULT
    FAULT --> RECOVERY
    RECOVERY --> DONE
    PREPARE --> FAILED
    BASELINE --> FAILED
    FAULT --> FAILED
    RECOVERY --> FAILED
    DONE --> [*]
    FAILED --> [*]
```

`DONE` and `FAILED` both require cleanup. An error must not bypass restoration.

## 3. Phase responsibilities

| Phase | Responsibility |
|---|---|
| IDLE | Wait for a new experiment request |
| PREPARE | Validate the target and scenario, snapshot original target state, prepare configuration, and start the load generator |
| BASELINE | Observe the target without the injected fault to establish baseline measurements |
| FAULT | Apply one allowed fault for its bounded duration and collect the cascade |
| RECOVERY | Remove the fault, restore the snapshot, and observe recovery |
| DONE | Persist final metrics/events and make the run available for replay and comparison |
| FAILED | Record the failure and execute the same cleanup guarantees |

## 4. Data flow

1. The user selects a guided scenario or custom fault in the UI.
2. The UI calls the ORBIT REST API.
3. The runner validates the request and snapshots target state.
4. The load generator starts against the target entrypoint.
5. ORBIT collects a baseline.
6. The fault injector applies the selected, time-bounded fault.
7. Metrics are sampled once per second and streamed to the browser over WebSocket.
8. The fault is removed; recovery is observed and the original snapshot is restored.
9. Metrics and events are persisted in SQLite.
10. The saved run can be replayed, exported as JSON, or compared with another run.

## 5. Metrics

The collector records one sample per service per second. The specified measurements are:

- p50 latency
- p95 latency
- Error rate
- CPU usage
- Memory usage
- Availability

The sample API exposes dependency latency and error counts through `/metrics`; Docker stats and probes provide additional observations.

## 6. Degradation and cascade timeline

Degradation is relative to the current run's baseline rather than a fixed absolute latency threshold. A service is considered degraded when any specified condition is met:

- p95 latency is greater than 3× its baseline.
- Error rate is greater than 5%.
- The service is down.

The cascade timeline records when each service first becomes degraded after fault start. This makes it possible to inspect the order in which an initial fault propagates.

## 7. Run comparison and replay

Two saved runs can be aligned on the fault-start time and compared using their metrics and summary measurements. Runs can be exported as JSON. Replay reads saved data and does not start or fault containers.
