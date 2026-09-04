# System Architecture & Technical Specifications

## 1. Architectural Philosophy

The **Structured Output Gateway** is designed on the principle of **Defensive Structured Engineering**. Large Language Models are non-deterministic reasoning engines that output probabilistic sequences of tokens. Mission-critical business systems, conversely, require deterministic type safety and domain invariant compliance.

### The Trust Hierarchy

```
┌─────────────────────────────────────────────────────────────┐
│ Layer 0: Provider Structured Constraints (OpenAI strict)    │
│ Layer 1: Strict JSON Parser (One Object, No Prose)          │
│ Layer 2: Authoritative Pydantic v2 Schema (extra="forbid")  │
│ Layer 3: Domain Business Rules (Decimal Math Invariants)     │
└─────────────────────────────────────────────────────────────┘
```

Each layer answers a distinct trust question:
1. **Layer 0 (Provider Native Constraint):** Did we strongly guide model sampling into valid tokens?
2. **Layer 1 (Strict Parser):** Is the raw output a single, structurally valid JSON object?
3. **Layer 2 (Pydantic v2):** Does the object conform to data types, field bounds, and regex constraints?
4. **Layer 3 (Business Validation):** Is the data internally consistent across fields (e.g. invoice arithmetic)?

---

## 2. Separation of Retry Domains

A critical architectural distinction is made between **Network Resilience** and **Validation Self-Repair**:

```
                  ┌───────────────────────────────┐
                  │    Attempt Execution Loop     │
                  └──────────────┬────────────────┘
                                 │
           ┌─────────────────────┴─────────────────────┐
           ▼                                           ▼
┌─────────────────────────────┐             ┌─────────────────────────────┐
│  Provider Resilience Retry  │             │  Validation Self-Repair     │
├─────────────────────────────┤             ├─────────────────────────────┤
│ Trigger: 429, 503, Timeout  │             │ Trigger: Parse/Schema/Math  │
│ Action: Jittered Backoff    │             │ Action: Corrective Prompt   │
│ Budget: Max 2 retries       │             │ Budget: Max 2 repairs       │
│ Counter: provider_retries   │             │ Counter: validation_retries │
└─────────────────────────────┘             └─────────────────────────────┘
```

### No-Progress Loop Termination

To prevent wasted tokens and latency budget exhaustion when a model gets stuck in an error loop, the gateway computes a cryptographic SHA-256 fingerprint:

$$\text{Signature} = \text{SHA-256}(\text{Canonical\_JSON} \parallel \text{Sorted\_Issue\_Codes})$$

If consecutive repair attempts produce an identical signature, the orchestrator halts immediately with `VALIDATION_RETRY_EXHAUSTED`.

---

## 3. Privacy & Fail-Closed Audit Model

1. **Zero Raw Payload Ingestion**: Standard logs and database rows never store raw inputs, prompt templates, completions, or customer PII.
2. **Fail-Closed Guarantee**: The gateway persists a `RECEIVED` row before dispatching provider tokens. If the initial audit write fails, the request fails closed immediately.
3. **Encrypted Idempotency**: Responses cached for `Idempotency-Key` replay are encrypted at rest with AES-256-GCM.
