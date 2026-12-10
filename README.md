# pdbi

REPOSITORY LINK (all code in here): https://github.com/ArchZak/pdbi

## Team
**Team Name**: See-you-later-aggregator

**Members:** 
- Aarash Zakari (AAZ48@pitt.edu)
- Nick Turek (NJT53@pitt.edu)

## System Architecture

### Architecture Diagram (core workflows)

![Architecture diagram](docs/architecture.png)


### Request Flow

The user first logs in through Cognito to receive a JWT in their browser. The user's request then goes from the browser through CloudFront and API Gateway, where the JWT is checked.
If the JWT is valid, the request moves inside the VPC to the load balancer, which forwards it to ECS. If the user is drafting a query with the wizard, ECS calls Bedrock to turn 
their description into a draft query. If a search is being run, the request moves to the "ingest" SQS queue and is picked up by a Lambda worker, which searches UniProt/PDB, gets the 
results, and saves them to S3. When the run is finished, an email is sent to the user via SNS. If the user requests to download a CSV of the results, the request follows the 
same path up to ECS, which moves it to the "CSV" SQS and Lambda worker. This Lambda converts the results in S3 to a CSV, and the browser receives a link to download the 
CSV directly from S3. For all of these requests, ECS checks DynamoDB to ensure the rate limit has not been hit and then records the current request.


### Core AWS Services

1. Cognito - authenticates the user and issues a JWT to the user's browser
2. CloudFront - public URL for app; caches app.js, account.js, and app.css at edge locations while ensuring that no traffic reaches the backend without going through it
3. API Gateway - HTTP API that lists public routes (ex. static files) and ensures that proper JWT auth is given for private API routes
4. VPC - private network to encapsulate ELB and ECS
5. ELB - internal load balancer that forwards requests from API Gateway to ECS and health checks the web app
6. ECS - runs wizard, checks user quotas (for rate limiting), starts UniProt/PDB searches, starts CSV downloads
7. Bedrock - hosts LLM that ECS calls as a part of the "draft with wizard" feature to turn user's description into draft query
8. DynamoDB - stores user account info, including current number of requests for rate limiting purposes
9. SQS - used to hold jobs for "ingest" and "download CSV" workflows
10. Lambda - worker that runs code to search UniProt/PDB (ingest workflow) or converts results in S3 to CSV (download CSV workflow)
11. CloudWatch - collects logs and usage metrics from lambda workers and ECS, allowing console user to view them on the dashboard
12. S3 - holds results for UniProt/PDB queries as well as the CSV that Lambda converts the parquet to
13. SNS - emails the user when their query run finishes

### Additional AWS Services (not in diagram)
14. IAM - handles permissioning throughout the system via roles and policies
15. ECR - stores image so that AWS services can use it

## Repository layout

- `backend/` contains the API, ingestion and export workers, local server, wizard provider, tests, fixtures, and shared Lambda/ECS Dockerfile.
- `frontend/` contains the browser workspace.
- `infra/` contains the Terraform modules.
- `docs/` contains the glossary and architecture decisions.

Run the commands below from the repository root.

## Local browser workspace

From the repository root run `pixi run dev`. The fixture workspace opens at
http://127.0.0.1:8765. For headless use or a different port, run
`pixi run -e test python backend/dev_server.py --port 8766`.

Choose **Sign in as Alice**, then **Draft with wizard**, review taxon 9606 and motif ACD, then **Run query**.
The manual form uses the same fields. Once both sources finish, download Parquet
or CSV. The sample yields three distinct sequences. Ctrl-C ends the session
and clears emulated runs. Downloaded files stay on your machine.

The loopback server supplies two selectable local test identities, dispatches to the
shared query API, and processes fixture pages through the ingestion and export
workers with Moto DynamoDB, S3, and SQS. Local downloads stream the saved object after
the API verifies access. No AWS account or model key is required.

### Run the real wizard locally

Run `pixi run -e test python backend/dev_server.py --bedrock --open` after signing
in with the AWS CLI. The model uses your SDK profile (the default profile unless
you set `AWS_PROFILE`) and invokes the US Nova 2 Lite inference profile from
us-east-1. Model calls incur Bedrock inference charges. Account, queue, and
search data still use local fixtures. Plain `pixi run dev` uses the offline wizard.

Sign in as Alice, enter “Find hemoglobin”, then answer “Human”. Review taxon
9606 and protein name hemoglobin before clicking Run. Clarifications use up
to six previous exchanges in page memory. Start over, reloading, and signing
out discard the conversation. Each account gets six wizard messages per rolling
minute independently of the three confirmed runs. Each model reply is capped
at 384 tokens. A model outage leaves the manual form available.

On ECS the real wizard is the default. The frontend task role grants model
invocation through the specified inference profile. Tasks need HTTPS access
to the us-east-1 Bedrock Runtime endpoint.

### Plug in a wizard

The offline fixture server loads `wizard_provider:draft_query`. To use your own
Python function, set `PDBI_WIZARD_PROVIDER=my_module:draft_query` when starting
the server. Place the module in `backend/` or on the Python import path. The function accepts a
plain string and returns either `{"organism": 9606, "motif": "ACD"}` or
`{"clarification": "Which organism should I search?"}`. The researcher can revise
the prompt and draft again. Keep model credentials in the server environment.
The browser sends proposed fields through shared validation and waits for Run.

## Search coverage

Organism is required. Supply a protein name, a literal motif, or both. For
example, send `{"organism":9606,"protein_name":"hemoglobin"}` to the shared API,
or enter **Find human proteins named hemoglobin** in the sample wizard. The
fixture CLI also accepts `--protein-name hemoglobin`.

Name search matches a case-insensitive whole phrase in a recorded name or alias.
UniProt uses recommended, alternative, and submitted names, including short
names. PDB uses the polymer entity description and macromolecular names.
A structure title alone cannot qualify a protein. All supplied criteria must
match the same source record before reconciliation. Both sources support these
filters. Live retrieval pages through organism candidates and checks names locally.

## Local query pipeline

Run from the repository root with Pixi on Apple Silicon macOS or x86-64 Linux.

```sh
pixi install --locked
pixi run pipeline run /tmp/pdbi-demo --organism 9606 --motif ACD
pixi run pipeline download /tmp/pdbi-demo parquet
pixi run pipeline download /tmp/pdbi-demo csv
pixi run -e test test
```

Use a fresh run directory for each new query. To continue an interrupted run, use
`pixi run pipeline resume /tmp/pdbi-demo`. A download command prints the path
to the saved file. CSV conversion streams from the completed Parquet file on
first request.

The two paginated JSON fixtures contain synthetic records that stand in for
UniProt and PDB responses. Use `--fixtures DIRECTORY` to supply a different
pair of files in the same format. Each outer array contains pages. Each record
has a source identifier, source-organism taxonomy ID, and one-letter sequence.
PDB fixture sequences represent deposited canonical polymer entity sequences.
An optional parent accession stays in the page data as a mapping.

The example returns three sequences. MACDEFG carries both source identifiers,
ACD is the shorter PDB construct, and WACDW appears only in UniProt. A matching
sequence from another organism is excluded. Checkpoints track each source
independently. Changing an unfinished fixture invalidates that source attempt.
A completed run can be downloaded even when the fixtures are unavailable.

Reconciliation uses a temporary SQLite index on disk to collect unique
sequence/source pairs. A fixed row order, sorted provenance, fixed row-group
size, and pinned Parquet writer keep exports repeatable in the same runtime.

## AWS pipeline exports

The Terraform module in `infra/pipeline` provisions a private results bucket, export
queue, dead-letter queue, and Lambda consumer. Its inputs are an environment-specific
`name` and the `image_uri` of the worker in regional ECR, pinned by digest.
Build the image from this directory for `linux/amd64` using
`docker buildx build -f backend/Dockerfile --platform linux/amd64 --provenance=false --load -t pdbi-export .`.
The environment stack supplies its own AWS provider and state backend.

An internal producer can publish a completed local run and request its CSV using
the module outputs and the same UUID for both operations:

```sh
pixi run python backend/cloud_exports.py publish /tmp/pdbi-demo "$RESULT_BUCKET" "$RUN_ID"
pixi run python backend/cloud_exports.py request-csv "$CSV_QUEUE_URL" "$RUN_ID"
```

The publisher needs permission to put and read the Parquet object and abort its
multipart uploads. The requester needs permission to send to the export queue.
The worker consumes `{"run_id":"<uuid>"}` and derives both keys under
`runs/<uuid>/`. A second delivery reuses the saved CSV. Failed messages are
retried and redriven to the dead-letter queue after five receives. The API can
serve a download once it verifies ownership and finds the requested object.

The worker stages the input and output under Lambda temporary storage. Together
they must fit in 10 GiB and the conversion must finish within 15 minutes. Larger
runs need another conversion strategy. Live ingestion uses the separate page worker below.


## Live query ingestion

The ingestion Lambda uses the same container image and a separate queue. Its role
can write source parts, query checkpoints, and final Parquet results. To submit a
query, set RESULT_BUCKET and INGEST_QUEUE_URL from the Terraform outputs, and
choose a fresh UUID for RUN_ID. The trusted submitter needs S3 read/write access
to the run checkpoint and permission to send to the ingestion queue.

```sh
pixi run python backend/cloud_ingest.py submit "$RUN_ID" --organism 9606 --motif ACD
pixi run python backend/cloud_ingest.py status "$RUN_ID"
pixi run python backend/cloud_ingest.py resume "$RUN_ID"
```

UniProt pages use the release header and cursor. RCSB searches by taxonomy
lineage, saves a sorted manifest of protein entity IDs for the attempt, then
hydrates up to 100 entities per message and checks the exact source taxon and
supplied name and motif filters locally. The manifest fixes membership. Entity sequences reflect
their individual retrieval times. Structure-to-UniProt references remain in the
staged parts.

The run checkpoint is `runs/<uuid>/query.json`. Each immutable page records its
continuation with its Parquet bytes. A replay can recover that continuation
without another API call. After three consecutive source restarts the worker
pauses that source. Resume queues unfinished work, including after an SQS
dead-letter event. Once both sources finish, a finalizer reconciles only their
successful attempts and publishes the saved Parquet. Finalization uses Lambda's
temporary disk for the parts, SQLite index, and export. Very large runs can
exceed its disk or time budget.

## Frontend and wizard query API

Set the optional `query_auth` module input to enable the browser app. Supply
`vpc_id` and `subnet_ids` (at least two private subnets in different availability
zones). Tasks require outbound HTTPS to Cognito's JWKS endpoint, ECR, CloudWatch
Logs, S3, SQS and DynamoDB through NAT or appropriate endpoints. Build the shared
image and supply its ECR digest. The `query_api_url` output is the same-origin app URL.

API Gateway serves public HTML, JavaScript, CSS and login configuration through
a VPC link to an internal ALB and private Fargate service. Its JWT authorizer
requires the route's `pdbi/read` or `pdbi/write` scope on every application API.
ECS verifies the access token and enforces per-run ownership; SQS is used by the
background ingestion and export workers. Lambda also consumes their dead-letter queues.

Terraform creates an email-verified Cognito user pool, domain and public client
by default. Signup, password reset and sign-in use Cognito hosted pages. The SPA
exchanges an authorization code using PKCE and state. It prompts for sign-in
again when its access token expires. To reuse a pool, supply `issuer`, `audience`
and the HTTPS hosted login `domain` together. Configure its public client for
the code flow, `openid pdbi/read pdbi/write` scopes, email recovery and the
gateway URL with trailing slash as both callback and sign-out URL. Existing
deployments using the Lambda browser integration must supply the subnet inputs,
new image and hosted-login configuration on migration.

### Accounts and history

`GET /api/account` returns the signed-in identity. `GET /api/history` lists that
identity's runs newest first, fifteen at a time; pass the returned `next_cursor`
as `cursor` for the next page. Open a run to see progress, resume, or download.
Run again loads the saved criteria for confirmation. `DELETE /api/history/{run_id}`
removes just the history entry. Saved results and submission receipts survive.
History starts with submissions through the account-enabled API. Previously saved
owned results can still be opened by run ID.

DynamoDB enforces per-identity rolling 60-second limits across tasks: 3 new runs,
60 account/history reads, 10 history changes and 180 status polls. Override via
the module's `user_limits` input. A quota rejection includes HTTP 429 and
`Retry-After` in seconds. The submit transaction atomically writes its quota
reservation, retry receipt and history entry. The same accepted key and criteria
can retry dispatch without consuming another slot. Drafting, resuming and
downloading do not consume new-run slots.

| Method and path | Request | Response |
| --- | --- | --- |
| POST /api/query/validate | JSON with integer `organism` and at least one of `protein_name` or `motif` | 200 with normalized `query`, or 400 with a `fields` map |
| POST /api/query | Same JSON and a UUID `Idempotency-Key` header | 202 with `run_id` and `status_url` |
| GET /api/query/{run_id} | | 200 with query, status, per-source progress, `can_resume`, and `can_download` |
| POST /api/query/{run_id}/resume | | 202 with current run status |
| POST /api/query/{run_id}/download?format=csv or parquet | | 200 with a signed URL when ready, or 202 while preparing CSV or partial Parquet |
| GET /api/query/{run_id}/download?format=csv or parquet | | Poll for the download; GET leaves the job unchanged |

For example, send `{"organism":9606,"motif":"a cd"}` to validation and display
the returned `{"query":{"organism":9606,"motif":"ACD"}}`. A researcher clicking
**Run** confirms that query. Generate a key with `crypto.randomUUID()` for that
click and keep it through network retries. Different criteria under the same
key return 409. **Run again** gets a fresh key. Replaying submission preserves
a paused run. Explicit resume continues it.

Poll the returned status URL with backoff. Run status is `running`,
`needs_resume`, or `complete`. Each entry in `sources` has `pages_completed`,
`paused`, and `complete`. Progress counts pages in the current source attempt.
A completed run enables Parquet download and on-demand CSV conversion. Stopped
runs and runs that need resume can download a **partial Parquet** once a source
page has been saved. The worker reconciles the pages recorded by the selected
checkpoint. Partial filenames include the snapshot ID. Resume continues the
original run. The final Parquet and CSV are available after completion. A new
partial request returns 409 while the run is active or has zero saved pages.
Poll the `poll_url` returned for a partial request to retrieve that snapshot.
A ready response contains `status: ready`, `url`,
and `expires_in_seconds: 300`. Treat the URL as a temporary bearer credential.
When a CSV request returns 202, poll the GET download route. A failed conversion
returns `needs_retry`; POST the download route again to retry. GET before the
first CSV request returns `not_requested`.

An unknown run and another user's run both return 404. Older, ownerless CLI runs
remain accessible through the trusted pipeline tools. Account history indexes new browser submissions by owner and run ID. Local API tests use API Gateway event fixtures and Moto.

## Deploy and monitor

Follow the [deployment guide](docs/deployment.md) for the first manual deployment,
GitHub OIDC releases, dev-to-prod promotion, dashboards, and email alerts.
