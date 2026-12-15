# ORBIT Safety Model

## 1. Safety promise

ORBIT must not permanently break a user's system. Every injected fault is reversible, bounded in time, and cleaned up even if the experiment fails or ORBIT shuts down unexpectedly.

**Read this document before implementing Docker control or fault injection.**

## 2. Non-negotiable rules

1. Only reversible faults are allowed.
2. Never delete a user's containers, volumes, or images.
3. Never edit the user's Docker Compose file.
4. Record the original state of target containers before any fault.
5. Persist the snapshot in SQLite before fault injection begins.
6. Cleanup runs on normal completion, errors, shutdown, and `POST /reset` / `orbit reset`.
7. Label resources ORBIT creates or modifies with `orbit.managed=true` and `orbit.run_id`.
8. On startup, find ORBIT-managed leftovers and restore them.
9. Every fault has a timer and a hard maximum duration.
10. Only services declared in `orbit.yaml` may be faulted.
11. Only one fault runs at a time in the MVP.
12. Use a graceful stop with a grace period or pause for crash experiments; do not use `kill`.
13. Warn before stopping a database and recommend development/test data only.
14. Bind the control server to `127.0.0.1` only.
15. Refuse remote Docker hosts.
16. Provide a dry-run mode that reports intended actions without applying them.

## 3. Snapshot and restore

Before injection, capture each target container's:

- Running or stopped state
- CPU limits
- Memory limits
- Attached networks

Persist the snapshot before applying any fault. Restore the captured state after the experiment, including when the runner enters `FAILED`.

The cleanup path must be safe to invoke more than once. Shutdown and reset must not leave a fault active.

## 4. Resource ownership and cleanup

Anything ORBIT creates or modifies must carry:

- `orbit.managed=true`
- `orbit.run_id=<experiment-id>`

These labels allow startup reconciliation to identify resources associated with an interrupted run. Cleanup must be scoped to ORBIT-managed resources and must not delete user-owned containers, volumes, or images.

## 5. Fault boundaries

Faults are constrained by the validated target description and by a hard duration limit. The MVP runs one fault at a time. Fault injection must not silently expand to services that are not listed in `orbit.yaml`.

## 6. Network fault strategy

- Sample target: Toxiproxy.
- BYO target: `netem` sidecar.

Host-level network tools are intentionally avoided because they are not reliable across Windows and macOS. The sidecar approach runs within Docker's Linux environment.

## 7. Local security boundary

Docker access is equivalent to highly privileged host access. Therefore:

- The ORBIT control server listens only on loopback (`127.0.0.1`).
- Remote Docker hosts are refused.
- BYO targets are local and should use development or test data.
- BYO targets are never hosted by ORBIT.

## 8. Validation before release

The specification identifies cross-platform validation as a risk. Validate Docker control, network-fault behaviour, cleanup, and recovery on Windows, macOS, and Linux. At least two external Compose stacks must pass the BYO acceptance test and recover fully.

The reusable service boundary, its supported operations, and current validation
limits are documented in [Fault-control services](fault-control.md). Its
in-process recovery is not a substitute for the runner persisting snapshots
before injection and restoring them during startup recovery.
