# RedAI-Web integration — future architecture specification

**Status: design only. Not implemented.** This release adds no RedAI-Web endpoints, buttons,
credentials, or hidden switches. No part of this document describes functionality that exists
today.

## Goal

Allow a model managed or trained in Genesis to be used by a RedAI-Web character through an
explicit, revocable, least-privilege connection:

```
Genesis (model owner)
  -> authorized model version
  -> deployment / inference endpoint (explicit, scoped)
  -> HTTPS + scoped credential
  -> RedAI-Web (character owner)
  -> character configuration -> user interaction
```

## Security requirements

1. **Two-sided consent.** The Genesis model owner enables sharing for a specific model version
   and organization scope. The RedAI-Web account owner selects that model. Neither side is
   auto-connected.
2. **Scoped API credentials.** A connection issues its own credential, stored only as a hash
   (or encrypted secret) server-side. The credential grants access to one model deployment only,
   never to the creating account, other models, datasets, checkpoints, workers, diagnostics, or
   audit logs.
3. **Explicit permissions.** A connection carries only `inference:generate` for the selected
   model version and optional usage limits. No admin, training, file, or organization-management
   scopes exist for this credential type.
4. **Revocation.** Revoking a connection invalidates its credential immediately and rejects
   new requests with HTTP 401/403. Existing character data in RedAI-Web is untouched; only the
   model binding stops working.
5. **Short-lived access.** Prefer an OAuth 2.0 client-credentials or authorization-code grant
   with short-lived access tokens (for example 15 minutes) and a rotatable refresh secret.
   Refresh/access tokens are never returned to browsers.
6. **Organization and model isolation.** The credential is bound to one organization (or
   personal account) and one model version. Cross-organization access is rejected with 404.
   Changing a model's visibility (private -> shared -> public) is auditable and explicit.
7. **HTTPS only.** All metadata and inference traffic uses HTTPS with certificate validation.
8. **Rate and usage limits.** Per-connection request limits, token limits, monthly quotas and
   timeout limits are configurable. Exceeding a limit returns 429 with `Retry-After` and does
   not affect other connections.
9. **Audit.** Record connection creation, rotation, revocation, model selection changes, and
   denied requests. Never store prompts, generated text, or API secrets in audit events.
10. **No cross-system account access.** Genesis must not receive RedAI-Web user credentials,
    private conversations, or account lists. RedAI-Web must not receive Genesis owner
    credentials, database access, server diagnostics, or unrelated organization data.

## Proposed Genesis API boundary (not implemented)

| Method | Path | Credential | Purpose |
| --- | --- | --- | --- |
| POST | `/api/v1/model-connections` | owner session + CSRF | Create a connection for one model version, return the secret once |
| GET | `/api/v1/model-connections` | owner session | List the owner's connections (masked identifiers, usage) |
| DELETE | `/api/v1/model-connections/{id}` | owner session + CSRF | Revoke immediately |
| POST | `/api/v1/model-connections/{id}/rotate` | owner session + CSRF | Rotate the secret |
| GET | `/api/v1/connection-api/models` | connection credential | Discover only the models bound to this credential |
| POST | `/api/v1/connection-api/models/{model_version_id}/inference` | connection credential | Run one inference request within limits |
| GET | `/api/v1/connection-api/usage` | connection credential | Read this connection's usage counters |

All paths are proposals. They must not be created until the deployment/inference runtime,
billing or quota policy, and abuse controls exist.

## Connection lifecycle

1. Owner marks a model version as deployable/shared for a specific purpose (future feature).
2. Owner creates a connection; Genesis shows the secret **once** and stores a hash.
3. RedAI-Web stores the secret encrypted server-side and selects the model in a character.
4. Requests are authenticated, authorized per connection, rate-limited, and audited.
5. Owner or RedAI-Web user revokes the connection; subsequent calls fail.
6. Owner switches the character to another authorized model without losing character data.

## Data handling

- Inference requests send only the prompt/messages required for that call.
- Genesis does not send training data, weights, checkpoints, or other models to RedAI-Web.
- Usage accounting stores counts, latency, and timestamps, not prompt content.
- Logs redact credentials and message content.

## Work deliberately postponed

- Model deployment/inference serving runtime in Genesis.
- OAuth/credential issuing, rotation, and scopes for external applications.
- Billing/quota enforcement.
- RedAI-Web client UI, character binding, and latency/usage dashboards.
- Privacy/legal review of processing prompts and generated content across both systems.
