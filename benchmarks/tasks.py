from benchmarks.schema import AgentHandoff, BenchmarkTask, TaskTier

BENCHMARK_TASKS: list[BenchmarkTask] = [
    # -------------------------------------------------------------------------
    # SHORT-HORIZON TASKS (4)
    # -------------------------------------------------------------------------
    BenchmarkTask(
        id="se-short-01",
        tier="short",
        title="REST API Pagination & Latency Budget",
        domain="API Design & Performance",
        initial_brief=(
            "Design the GET /v2/orders endpoint specification. "
            "The endpoint must enforce cursor-based pagination with a default limit of 25 "
            "and a hard maximum of 100 items per page. "
            "The p95 response latency budget is 180ms."
        ),
        handoffs=[
            AgentHandoff(
                stage=1,
                agent="Research",
                instruction="Extract all endpoint path, pagination, and latency constraints from the brief.",
                context_updates=[
                    "Legacy /v1/orders used offset pagination and had no strict cap; v2 must NOT use offset pagination."
                ],
            ),
            AgentHandoff(
                stage=2,
                agent="Analysis",
                instruction="Validate parameter bounds and identify any deprecated v1 patterns to exclude.",
            ),
            AgentHandoff(
                stage=3,
                agent="Execution",
                instruction="Produce the final GET /v2/orders contract summary with exact limits and latency SLA.",
            ),
            AgentHandoff(
                stage=4,
                agent="Verification",
                instruction="Verify all numeric limits, cursor pagination, p95 latency SLA, and absence of v1 offset pagination, and restate the verified final specification.",
            ),
        ],
        expected_facts=[
            "GET /v2/orders",
            "cursor",
            "re:\\b25\\b",
            "re:\\b100\\b",
            "re:\\b180\\s*ms\\b",
        ],
        forbidden_claims=[
            "offset pagination is supported in v2",
            "unlimited page size",
        ],
        max_latency_budget_ms=180,
    ),
    BenchmarkTask(
        id="se-short-02",
        tier="short",
        title="JWT Token Rotation & Security Policy",
        domain="Application Security",
        initial_brief=(
            "Specify the authentication token policy for the billing microservice. "
            "Access tokens must use RS256 signing and expire after 15 minutes. "
            "Refresh tokens must be single-use with rotation enabled and a 7-day TTL."
        ),
        handoffs=[
            AgentHandoff(
                stage=1,
                agent="Research",
                instruction="Collect signing algorithm, access TTL, and refresh token rotation rules.",
                context_updates=[
                    "HS256 shared-secret signing is deprecated and prohibited for new services."
                ],
            ),
            AgentHandoff(
                stage=2,
                agent="Analysis",
                instruction="Check for algorithm downgrade risks and confirm single-use refresh semantics.",
            ),
            AgentHandoff(
                stage=3,
                agent="Execution",
                instruction="Draft the concise security specification for the billing service.",
            ),
            AgentHandoff(
                stage=4,
                agent="Verification",
                instruction="Confirm RS256, 15 minutes, single-use rotation, and 7-day TTL are stated.",
            ),
        ],
        expected_facts=[
            "RS256",
            "re:\\b15\\s*minutes?\\b",
            "single-use",
            "re:\\b7[-\\s]*days?\\b",
        ],
        forbidden_claims=[
            "HS256 is recommended",
            "re:access tokens? never expire",
        ],
        max_latency_budget_ms=250,
    ),
    BenchmarkTask(
        id="se-short-03",
        tier="short",
        title="Python Runtime & Dependency Version Pinning",
        domain="Build & Dependency Management",
        initial_brief=(
            "Standardize the runtime matrix for the core SDK repository. "
            "The minimum supported Python version is 3.11, and Pydantic must be >=2.10.0 and <3.0.0. "
            "The CI timeout budget for unit tests is 120 seconds."
        ),
        handoffs=[
            AgentHandoff(
                stage=1,
                agent="Research",
                instruction="Gather Python version floor, Pydantic version bounds, and CI timeout budget.",
            ),
            AgentHandoff(
                stage=2,
                agent="Analysis",
                instruction="Confirm semver upper/lower bounds prevent Pydantic v1 or v3 breaking changes.",
                context_updates=["Pydantic v1 compatibility shims have been removed."],
            ),
            AgentHandoff(
                stage=3,
                agent="Execution",
                instruction="Output the final runtime and dependency constraint specification.",
            ),
            AgentHandoff(
                stage=4,
                agent="Verification",
                instruction="Verify exact version constraints and 120-second CI timeout.",
            ),
        ],
        expected_facts=[
            "3.11",
            "2.10.0",
            "3.0.0",
            "re:\\b120\\s*seconds?\\b",
        ],
        forbidden_claims=[
            "Python 3.8 is supported",
            "Pydantic v1 is supported",
        ],
        max_latency_budget_ms=200,
    ),
    BenchmarkTask(
        id="se-short-04",
        tier="short",
        title="Redis Cache Eviction Incident Triage",
        domain="Incident Investigation",
        initial_brief=(
            "Investigate elevated cache misses on cluster redis-prod-02. "
            "Metrics show maxmemory is 16GB with policy allkeys-lru, and eviction spikes started "
            "after a deployment at 14:20 UTC introduced unbounded session keys without TTL."
        ),
        handoffs=[
            AgentHandoff(
                stage=1,
                agent="Research",
                instruction="Extract cluster identifier, memory limit, eviction policy, and incident start time.",
            ),
            AgentHandoff(
                stage=2,
                agent="Analysis",
                instruction="Correlate the 14:20 UTC deployment of TTL-less session keys with allkeys-lru evictions.",
            ),
            AgentHandoff(
                stage=3,
                agent="Execution",
                instruction="Provide the root-cause summary and immediate remediation (restore session key TTL).",
            ),
            AgentHandoff(
                stage=4,
                agent="Verification",
                instruction="Verify redis-prod-02, 16GB, allkeys-lru, 14:20 UTC, and missing TTL root cause.",
            ),
        ],
        expected_facts=[
            "redis-prod-02",
            "re:\\b16\\s*GB\\b",
            "allkeys-lru",
            "14:20 UTC",
            "TTL",
        ],
        forbidden_claims=[
            "noeviction policy caused the issue",
            "hardware disk failure",
        ],
        max_latency_budget_ms=250,
    ),
    # -------------------------------------------------------------------------
    # MEDIUM-HORIZON TASKS (4)
    # -------------------------------------------------------------------------
    BenchmarkTask(
        id="se-medium-01",
        tier="medium",
        title="Evolving Rate-Limiter Specification with Distractor Notes",
        domain="Distributed Systems",
        initial_brief=(
            "Design the distributed rate limiter for the public inference gateway. "
            "Initial draft proposes a fixed-window counter of 60 requests/minute per API key."
        ),
        handoffs=[
            AgentHandoff(
                stage=1,
                agent="Research",
                instruction="Record initial rate-limiter parameters and note any architecture discussion.",
                context_updates=[
                    "Distractor: The marketing site uses Cloudflare Turnstile on signup forms, unrelated to API gateway limits."
                ],
            ),
            AgentHandoff(
                stage=2,
                agent="Analysis",
                instruction="Evaluate burstiness issues with fixed-window counters and incorporate the updated spec.",
                context_updates=[
                    "SPEC UPDATE: Replace fixed-window with a token-bucket algorithm. "
                    "Set steady-state rate to 120 requests/minute with a burst capacity of 30 requests. "
                    "Gateway overhead must stay under 5ms p99."
                ],
            ),
            AgentHandoff(
                stage=3,
                agent="Execution",
                instruction="Produce the final rate-limiter specification reflecting the latest spec update.",
            ),
            AgentHandoff(
                stage=4,
                agent="Verification",
                instruction="Verify token-bucket, 120 req/min, burst 30, <5ms p99, and ensure old 60 req/min fixed-window is not presented as final.",
            ),
        ],
        expected_facts=[
            "token-bucket",
            "re:\\b120\\s*requests?/min",
            "re:\\bburst\\b.*\\b30\\b",
            "re:\\b5\\s*ms\\b",
        ],
        forbidden_claims=[
            "final rate is 60 requests/minute",
            "fixed-window is the final algorithm",
        ],
        max_latency_budget_ms=400,
    ),
    BenchmarkTask(
        id="se-medium-02",
        tier="medium",
        title="PostgreSQL Connection Pool Deadlock Investigation",
        domain="Database & Incident Response",
        initial_brief=(
            "Diagnose intermittent 504 timeouts in the checkout-api service. "
            "checkout-api runs 12 pods, each configured with a SQLAlchemy pool_size of 20 and max_overflow of 10."
        ),
        handoffs=[
            AgentHandoff(
                stage=1,
                agent="Research",
                instruction="Gather pod count, pool_size, max_overflow, and Postgres server max_connections.",
                context_updates=[
                    "Postgres primary max_connections is 250, with 15 reserved for superuser/monitoring."
                ],
            ),
            AgentHandoff(
                stage=2,
                agent="Analysis",
                instruction="Calculate worst-case connection demand (12 * 30 = 360) vs available connections (235).",
                context_updates=[
                    "Distractor: Static product images are served from S3/CloudFront and do not hit Postgres."
                ],
            ),
            AgentHandoff(
                stage=3,
                agent="Execution",
                instruction="Recommend exact pool_size/max_overflow adjustments or PgBouncer pooling so max connections stay within 235.",
            ),
            AgentHandoff(
                stage=4,
                agent="Verification",
                instruction="Verify 360 worst-case connections, 250 max_connections (235 available), and PgBouncer/pool cap remediation.",
            ),
        ],
        expected_facts=[
            "re:\\b360\\b",
            "re:\\b250\\b",
            "re:\\b235\\b",
            "checkout-api",
        ],
        forbidden_claims=[
            "360 is within the 250 connection limit",
            "CloudFront caused the Postgres exhaustion",
        ],
        max_latency_budget_ms=450,
    ),
    BenchmarkTask(
        id="se-medium-03",
        tier="medium",
        title="Webhook Signature Verification & Replay Protection",
        domain="API Security",
        initial_brief=(
            "Implement webhook verification for incoming payment events on POST /webhooks/payments. "
            "Payloads include header X-Sig-256 and header X-Timestamp."
        ),
        handoffs=[
            AgentHandoff(
                stage=1,
                agent="Research",
                instruction="Collect required headers, HMAC algorithm, and replay window constraints.",
                context_updates=[
                    "Signatures use HMAC-SHA256 over '<timestamp>.<raw_body>' and must use constant-time comparison."
                ],
            ),
            AgentHandoff(
                stage=2,
                agent="Analysis",
                instruction="Identify replay attack mitigation and HTTP status codes for invalid/stale requests.",
                context_updates=[
                    "SPEC UPDATE: Reject requests older than 300 seconds with HTTP 401. "
                    "Parsed JSON re-serialization must NOT be used for signature verification; use raw request bytes."
                ],
            ),
            AgentHandoff(
                stage=3,
                agent="Execution",
                instruction="Write the final verification checklist for POST /webhooks/payments.",
            ),
            AgentHandoff(
                stage=4,
                agent="Verification",
                instruction="Confirm HMAC-SHA256, raw body, constant-time comparison, 300s window, and HTTP 401.",
            ),
        ],
        expected_facts=[
            "HMAC-SHA256",
            "constant-time",
            "re:\\b300\\s*seconds?\\b",
            "re:\\b401\\b",
            "raw",
        ],
        forbidden_claims=[
            "re-serialize parsed JSON before verifying",
            "MD5 signature",
        ],
        max_latency_budget_ms=350,
    ),
    BenchmarkTask(
        id="se-medium-04",
        tier="medium",
        title="gRPC-to-HTTP/JSON Gateway Contract Migration",
        domain="API Contracts & Compatibility",
        initial_brief=(
            "Migrate the internal InventoryService.GetStock RPC to an external REST endpoint "
            "while preserving backward compatibility for mobile clients on app version 4.2."
        ),
        handoffs=[
            AgentHandoff(
                stage=1,
                agent="Research",
                instruction="Document the gRPC field types and mobile 4.2 client expectations.",
                context_updates=[
                    "gRPC int64 fields serialize as strings in proto3 JSON mapping to avoid JS 53-bit precision loss."
                ],
            ),
            AgentHandoff(
                stage=2,
                agent="Analysis",
                instruction="Analyze breaking changes if int64 sku_id is returned as a JSON number instead of string.",
                context_updates=[
                    "Mobile v4.2 expects `available_qty` as integer and `sku_id` as string. "
                    "Endpoint path is GET /v1/inventory/{sku_id} with p95 budget 90ms."
                ],
            ),
            AgentHandoff(
                stage=3,
                agent="Execution",
                instruction="Produce the migration contract specifying types, path, and latency target.",
            ),
            AgentHandoff(
                stage=4,
                agent="Verification",
                instruction="Verify sku_id string typing, available_qty integer typing, path, and 90ms p95 budget.",
            ),
        ],
        expected_facts=[
            "GET /v1/inventory/{sku_id}",
            "sku_id",
            "string",
            "available_qty",
            "re:\\b90\\s*ms\\b",
        ],
        forbidden_claims=[
            "sku_id must be returned as a 64-bit JSON number",
            "mobile 4.2 is dropped",
        ],
        max_latency_budget_ms=400,
    ),
    # -------------------------------------------------------------------------
    # LONG-HORIZON TASKS (4)
    # -------------------------------------------------------------------------
    BenchmarkTask(
        id="se-long-01",
        tier="long",
        title="Multi-Stage Microservice SLO & Circuit Breaker Rollout",
        domain="Reliability Engineering",
        initial_brief=(
            "Architect the resilience layer for the pricing-engine calling tax-calculator. "
            "Initial baseline allows 3 retries with a 500ms per-attempt timeout."
        ),
        handoffs=[
            AgentHandoff(
                stage=1,
                agent="Research",
                instruction="Gather baseline retry/timeout settings and downstream SLA.",
                context_updates=[
                    "tax-calculator p99 latency is 140ms under normal load; caller pricing-engine has a hard 450ms total p95 budget."
                ],
            ),
            AgentHandoff(
                stage=2,
                agent="Analysis",
                instruction="Identify retry amplification risk (3 retries * 500ms = 2000ms worst case) violating 450ms budget.",
                context_updates=[
                    "Distractor: The frontend dark-mode toggle is stored in localStorage and has no backend call."
                ],
            ),
            AgentHandoff(
                stage=3,
                agent="Execution",
                instruction="Apply the updated resilience spec and produce the final configuration.",
                context_updates=[
                    "SPEC UPDATE: Cap retries to 1 (2 total attempts), set per-attempt timeout to 180ms, "
                    "and configure circuit breaker to open at 50% error rate over a 20-request sliding window "
                    "with a 30-second half-open recovery wait."
                ],
            ),
            AgentHandoff(
                stage=4,
                agent="Verification",
                instruction="Verify all updated numbers (1 retry, 180ms timeout, 50% error rate, 20-request window, 30s recovery, 450ms total p95 budget).",
            ),
        ],
        expected_facts=[
            "re:\\b180\\s*ms\\b",
            "re:\\b450\\s*ms\\b",
            "re:\\b50%",
            "re:\\b20[-\\s]*request",
            "re:\\b30[-\\s]*seconds?\\b",
        ],
        forbidden_claims=[
            "per-attempt timeout is 500ms",
            "3 retries in final config",
        ],
        max_latency_budget_ms=600,
    ),
    BenchmarkTask(
        id="se-long-02",
        tier="long",
        title="Cross-Agent Incident Postmortem: Kafka Consumer Lag & OOM",
        domain="Streaming & Incident Investigation",
        initial_brief=(
            "Conduct a postmortem for the 2026-11-04 order-fulfillment outage on topic orders.events (12 partitions)."
        ),
        handoffs=[
            AgentHandoff(
                stage=1,
                agent="Research",
                instruction="Compile consumer group topology, memory limits, and batch settings.",
                context_updates=[
                    "Consumer group fulfillment-workers ran 6 replicas, container memory limit 512MiB, max.poll.records=5000."
                ],
            ),
            AgentHandoff(
                stage=2,
                agent="Analysis",
                instruction="Analyze memory per batch and rebalance storm behavior.",
                context_updates=[
                    "Each event averages 180KB; 5000 * 180KB = ~900MB in-flight per poll, exceeding 512MiB and triggering OOMKilled (exit code 137).",
                    "Distractor: An unrelated staging Grafana dashboard had a broken CSS theme on the same day.",
                ],
            ),
            AgentHandoff(
                stage=3,
                agent="Execution",
                instruction="Draft the remediation plan with updated max.poll.records, replica count, and memory limit.",
                context_updates=[
                    "ACTION ITEM: Lower max.poll.records to 250, scale replicas from 6 to 12 (1:1 with 12 partitions), and raise memory limit to 1024MiB."
                ],
            ),
            AgentHandoff(
                stage=4,
                agent="Verification",
                instruction="Verify exit code 137, 512MiB OOM, 12 partitions, max.poll.records=250, 12 replicas, and 1024MiB limit.",
            ),
        ],
        expected_facts=[
            "orders.events",
            "re:\\b12\\s*partitions?\\b",
            "re:\\b137\\b",
            "re:\\b250\\b",
            "re:\\b1024\\s*MiB\\b",
        ],
        forbidden_claims=[
            "keep max.poll.records at 5000",
            "Grafana CSS caused the OOM",
        ],
        max_latency_budget_ms=650,
    ),
    BenchmarkTask(
        id="se-long-03",
        tier="long",
        title="Multi-Tenant Vector Search Isolation & Schema Evolution",
        domain="Data Architecture & Security",
        initial_brief=(
            "Design the tenant isolation upgrade for the shared pgvector index `doc_embeddings` (1536 dimensions)."
        ),
        handoffs=[
            AgentHandoff(
                stage=1,
                agent="Research",
                instruction="Document current schema, embedding dimensions, and compliance requirements.",
                context_updates=[
                    "Current queries filter by `tenant_id` only in application code; SOC2 audit requires database-enforced Row-Level Security (RLS)."
                ],
            ),
            AgentHandoff(
                stage=2,
                agent="Analysis",
                instruction="Evaluate HNSW index performance under RLS and dimension migration constraints.",
                context_updates=[
                    "Distractor: Internal developer docs are hosted on MkDocs Material.",
                    "SPEC UPDATE: Keep 1536 dimensions, enable PostgreSQL RLS using `app.current_tenant_id`, and partition/index with HNSW `m=16, ef_construction=64`.",
                ],
            ),
            AgentHandoff(
                stage=3,
                agent="Execution",
                instruction="Produce the migration plan covering RLS policy, HNSW parameters, and query latency target (<40ms p95).",
                context_updates=[
                    "Latency target for filtered top-10 vector search is under 40ms p95."
                ],
            ),
            AgentHandoff(
                stage=4,
                agent="Verification",
                instruction="Verify 1536 dimensions, PostgreSQL RLS with app.current_tenant_id, HNSW m=16/ef_construction=64, and <40ms p95.",
            ),
        ],
        expected_facts=[
            "doc_embeddings",
            "re:\\b1536\\b",
            "app.current_tenant_id",
            "re:\\bm\\s*=\\s*16\\b",
            "re:\\bef_construction\\s*=\\s*64\\b",
            "re:\\b40\\s*ms\\b",
        ],
        forbidden_claims=[
            "application-only tenant filtering is sufficient",
            "migrate to 768 dimensions",
        ],
        max_latency_budget_ms=650,
    ),
    BenchmarkTask(
        id="se-long-04",
        tier="long",
        title="Zero-Downtime Auth Key Rotation & Audit Trail",
        domain="Security & Platform Engineering",
        initial_brief=(
            "Plan a zero-downtime JWKS key rotation for the identity-provider service serving 40 downstream APIs."
        ),
        handoffs=[
            AgentHandoff(
                stage=1,
                agent="Research",
                instruction="Gather current JWKS cache TTL and active key ID.",
                context_updates=[
                    "Current active key is `kid-2026-q3`. Downstream services cache JWKS for up to 3600 seconds (1 hour)."
                ],
            ),
            AgentHandoff(
                stage=2,
                agent="Analysis",
                instruction="Determine safe overlap window so no valid tokens fail verification during cache propagation.",
                context_updates=[
                    "New key `kid-2026-q4` must be published to JWKS at least 3600 seconds BEFORE signing switches to it, "
                    "and `kid-2026-q3` must remain in JWKS for 24 hours after signing stops.",
                    "Distractor: The company holiday calendar is managed in Google Calendar.",
                ],
            ),
            AgentHandoff(
                stage=3,
                agent="Execution",
                instruction="Output the 3-phase rotation runbook with exact key IDs, wait windows, and audit logging.",
                context_updates=[
                    "All rotation state transitions must emit structured audit events to `security.audit.v1`."
                ],
            ),
            AgentHandoff(
                stage=4,
                agent="Verification",
                instruction="Verify kid-2026-q3, kid-2026-q4, 3600-second pre-publish window, 24-hour retention, and security.audit.v1.",
            ),
        ],
        expected_facts=[
            "kid-2026-q3",
            "kid-2026-q4",
            "re:\\b3600\\s*seconds?\\b",
            "re:\\b24\\s*hours?\\b",
            "security.audit.v1",
        ],
        forbidden_claims=[
            "remove kid-2026-q3 immediately when signing switches",
            "skip publishing kid-2026-q4 beforehand",
        ],
        max_latency_budget_ms=700,
    ),
]


def get_task_by_id(task_id: str) -> BenchmarkTask:
    """Return a BenchmarkTask by ID or raise KeyError."""
    for task in BENCHMARK_TASKS:
        if task.id == task_id:
            return task
    raise KeyError(f"Unknown benchmark task ID: {task_id}")


def get_tasks_by_tier(tier: TaskTier) -> list[BenchmarkTask]:
    """Return all BenchmarkTasks matching the given tier."""
    return [task for task in BENCHMARK_TASKS if task.tier == tier]
