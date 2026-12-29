# Sprint B — Phase 2: Configurable Step Limit, Pause/Resume & Emergency Stop

- **Status:** Done

## Tasks
- [x] Replace hardcoded `--max-steps 50` in `orca-plugin/src/worker.ts` with a configurable setting.
- [x] Add Pause / Resume controls preserving `seen_hashes` and step count.
- [x] Add Emergency Stop terminating `orca-loop` and any managed child processes immediately.
- [x] Verify cleanly in unit tests and `orca plugin validate`.
