# FridgeASSIST 2.0: Documentation Pack

**Version:** 1.0  |  **Date:** 19 Sep 2026  |  **Status:** Draft for owner review  |  **Scope:** Fix the existing project (v1: "Fridge Helper / Smart Fridge Hub / FridgeGuard Pro") into a correct, secure, testable v2. The flagship "unique idea" (Part 5 of the earlier discussion) is intentionally **out of scope**; forward-compatible data structures are noted, not built.

## How to read this pack

| # | Document | Question it answers |
|---|---|---|
| 01 | Project Document (PD) | What are we building, why, what is the baseline? |
| 02 | Business Requirements (BRD) | What value/goals justify the work? |
| 03 | Product Requirements (PRD) | Who is it for, which features? |
| 04 | Software Requirements Specification (SRS) | What must the software do (testable)? |
| 05 | Functional Requirements (FRD) | Module-by-module behaviour and acceptance |
| 06 | Technical Requirements (TRD) | Stack, models, budgets, IoT spec |
| 07 | Software Architecture (SAD) | Structure and why |
| 08 | Technical Design (TDD) | Algorithms, API, plus the test-driven-development plan |
| 09 | Database and ER | Tables and relations |
| 10 | UI/UX and Wireframes | Screens, flows, design system |
| 11 | User Stories and Use Cases | Behaviour from the user's side |
| 12 | Roadmap | What, when, exit criteria |
| 13 | Risk Register | What can go wrong |
| 14 | Security Plan | Threat model and controls |
| 15 | Test Plan | Testing incl. ML evaluation |
| 16 | Quality Assurance Plan (QAP) | Process, roles, defects, release |
| 17 | Dataset Plan | Datasets, exact links, why, how used |
| 18 | Remediation Backlog | Every v1 issue → fix → proof |
| 19 | Engineering Changelog (`PROJECT_LOG.md`) | Full chronological step-by-step development log across all phases & priorities |
| 20 | Implementation Audit (`PROJECT_SUMMARY.md`) | Metric evaluations, benchmark results, and verification proofs |
| - | `schema.sql`, `openapi.yaml` | Machine-readable DB and API contract |

**Acronym note (TDD):** used as **Technical Design Document**; doc 08 also holds the **Test-Driven Development** plan.

## Ground rules
1. Every claim is measurable; targets marked *(proposed)* are re-baselined in Phase 0 then frozen.
2. IDs (`BR-`, `FR-`, `NFR-`) are stable and used in tests.
3. v1 facts come from a static audit of the uploaded repo.
4. Dataset facts were checked against source pages on 19 Sep 2026; licences must be verified by you (Dataset Plan §7).
5. **Food-safety stance:** this system gives a *visual freshness indicator and storage-date guidance*. It never states that food is "safe to eat". It is not a substitute for smell, packaging dates, or official food-safety guidance.
