# Sprint B — Phase 2: Configurable Step Limit, Pause/Resume & Emergency Stop

- **Status:** Planned

## Tasks
- [ ] Replace hardcoded `--max-steps 50` in `orca-plugin/src/worker.ts` with a configurable setting.
- [ ] Add Pause / Resume controls preserving `seen_hashes` and step count.
- [ ] Add Emergency Stop terminating `orca-loop` and any managed child processes immediately.
- [ ] Verify cleanly in unit tests and `orca plugin validate`.
