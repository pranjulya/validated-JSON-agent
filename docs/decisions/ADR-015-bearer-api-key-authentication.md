# ADR-015: Static Bearer API Key Authentication

## Status
Accepted

## Context
Enterprise IAM (OAuth2/OIDC/JWT) adds significant operational overhead for internal microservice and gateway use cases in V1.

## Decision
All `/v1/*` endpoints are secured via static Bearer API keys injected through environment configuration. Health check endpoints (`/health/*`) remain unauthenticated.
