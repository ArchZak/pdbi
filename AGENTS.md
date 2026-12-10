# Working in pdbi

Aarash owns the query pipeline and structured query validation. Nick owns accounts and account-to-result metadata. Both contribute to the LLM wizard. Keep the query runner callable by the manual form and the wizard through the same validated fields.

## Development

Keep Python modules, tests, fixtures, and the Lambda image build under backend/. Use Pixi from the repository root. Keep pixi.toml and pixi.lock in sync. Run `pixi run -e test test` for the local and emulated AWS suites. The default environment supplies the runtime dependencies. The test environment adds Moto.

Read docs/GLOSSARY.md and docs/adr before changing query semantics, recovery, or exports. Update this file alongside changes to ownership, entry points, or verification commands.

## Pipeline

- The first milestone searches UniProt and PDB by source organism plus a recorded protein name, literal sequence motif, or both. Apply all filters to each source record before reconciliation. The fixture runner uses local checkpoints. The live entry point is backend/cloud_ingest.py. Each SQS page message targets a single source and attempt. The S3 checkpoint uses an ETag precondition.
- Page writes precede checkpoints. A source restart replaces the entire interrupted attempt. Preserve work from completed sources.
- Group by UniProt-compatible CRC64 and compare normalized sequences. Keep distinct sequences on collisions. Preserve contributing source identifiers.
- A completed run owns immutable Parquet bytes. Partial Parquet exports use frozen source checkpoints and a separate object key. Preserve the run checkpoint when exporting a partial result. Local and cloud CSV downloads use the same converter and preserve row order and provenance.
- The SQS export worker consumes a trusted run UUID. The account/API layer checks ownership before requesting an export or signing a download URL.
- Keep named architecture nodes in `infra/pipeline/components/` and reusable AWS definitions in `infra/pipeline/modules/aws/`. The root composes the pipeline and `api/main.tf` wires the optional browser stack. Preserve resource addresses with moved blocks when relocating existing resources. Validate infrastructure changes with `terraform -chdir=infra/pipeline fmt -recursive -check`, `terraform -chdir=infra/pipeline init -backend=false`, and `terraform -chdir=infra/pipeline validate`.
- The browser and wizard share the authenticated routes in backend/query_api.py. Validate drafts without creating runs. Bind submission retries to the verified owner and idempotency key. Preserve pauses on retries and check ownership before each run-specific action. Keep the README endpoint table in sync.

Use `pixi run dev` for the loopback fixture UI. Keep wizard providers server-side and draft-only. The dev server substitutes fixture page retrieval and routes review, submission, and downloads through the shared query API.

Serve browser routes through the JWT-authorized gateway and private ECS service. Enforce account quotas by verified issuer/subject in DynamoDB. Keep history removal independent of saved results and idempotency receipts. Use Alice and Bob in the local workspace for ownership tests.

The ECS wizard uses Bedrock Converse. Keep drafts server-validated, conversational context transient, and wizard message quotas independent of query submission. Use the offline provider in automated tests.

Run Terraform checks from the repo root with `terraform fmt -recursive -check infra`. Initialize and validate infra/bootstrap, infra/pipeline, and infra/environment, then run `terraform -chdir=infra/environment test` for mocked environment plans. Keep the first deployment manual and promote only a dev-verified image digest. See docs/deployment.md.
