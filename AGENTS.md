# Agent notes

- `Implementation.md` is the source of truth. Section 1.1 amendments override earlier sentences.
- Work one phase at a time. Do not scaffold future phases.
- Do not change retry limits, schema semantics, privacy behavior, or public contracts without an ADR.
- Current phase: Phase 16 complete (Production Packaging: Dockerfile non-root, docker-compose + migrate init, /health/ready, drain 70s, smoke; gates green). Next: Phase 17 Evaluation and Resilience Validation.
