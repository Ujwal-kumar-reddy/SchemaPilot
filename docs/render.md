# Render deployment handoff

This configuration builds React and FastAPI into one Docker web service in Singapore and provisions a private Render PostgreSQL 17 database in the same region. The Blueprint uses free plans for an initial demo and disables automatic code deploys. Region and plan are explicit choices in the file. Review both before the first Blueprint sync.

FastAPI serves the React HTML, deep links and fingerprinted assets on the same origin as /api/v1. Uvicorn listens on 0.0.0.0 and reads Render's PORT. The readiness path /api/v1/health/ready checks the installed Alembic revision. The startup command serializes the application metadata upgrade with a PostgreSQL advisory lock before starting the listener. The React build, Alembic migrations, frozen model and evaluation artifacts, and the local RAG index are packaged in the image. The image omits inference dependencies, and the web service reports inference as unavailable while keeping evaluation data accessible. Public sandbox execution is disabled in the Render profile, including if sandbox secrets are accidentally added.

Render terminates public HTTPS. The app uses a secure, HTTP-only, host-only cookie and exact HTTPS Origin checks. The verified custom domain must be included in AUTH_ORIGINS before it becomes the host for health probes. PostgreSQL external access is blocked by the Blueprint. Render's internal PostgreSQL certificates are self-signed, so the Render-private connection requires TLS without hostname verification. Other production database targets require verified TLS. The launcher leaves forwarded headers untrusted. The existing per-account login limit remains effective, and IP-based controls can share a proxy's rate bucket until trusted ingress addresses are verified. [Render PostgreSQL connections](https://render.com/docs/postgresql-creating-connecting) · [Render health checks](https://render.com/docs/health-checks)

## Publish to the existing GitHub repository after review

The source folder has no `.git` metadata. The existing public GitHub repository is [Ujwal-kumar-reddy/SchemaPilot](https://github.com/Ujwal-kumar-reddy/SchemaPilot). GitHub reported `main` as its default branch and an empty repository on December 18, 2026. The first approved publication therefore needs the complete audited project. Recheck the remote before copying files in case someone has published changes since verification.

From PowerShell, the following commands clone the existing repository and prepare its local `main` branch for review. They stop if the remote contains branches or tags or if the checkout directory already exists.

~~~powershell
$prepared = 'C:\Users\iamab\OneDrive\Documents\SchemaPilot'
$existingRepo = 'https://github.com/Ujwal-kumar-reddy/SchemaPilot.git'
$checkout = Join-Path (Split-Path -Parent $prepared) 'SchemaPilot-render-review'
if (Test-Path -LiteralPath $checkout) { throw 'Use a fresh checkout directory' }
$remoteRefs = @(git ls-remote --heads --tags -- $existingRepo)
if ($LASTEXITCODE -ne 0) { throw 'Unable to read the existing remote' }
if ($remoteRefs.Count -gt 0) { throw 'Remote has history. Clone it and merge the prepared source after review.' }
git clone -- $existingRepo $checkout
if ($LASTEXITCODE -ne 0) { throw 'Clone failed' }
git -C $checkout symbolic-ref HEAD refs/heads/main
if ($LASTEXITCODE -ne 0) { throw 'Unable to select main' }
$metadata = Join-Path $checkout '.git'
$files = @(git -c core.quotePath=false "--git-dir=$metadata" "--work-tree=$prepared" ls-files --others --exclude-standard)
if ($LASTEXITCODE -ne 0 -or $files.Count -eq 0) { throw 'No source inventory was produced' }
$approvedRoot = '^(?:\.env\.example|\.gitignore|Dockerfile\.render(?:\.dockerignore)?|README\.md|render\.yaml|docker-compose\.yml|compose\.production\.yml)$|^(?:backend|deploy|docs|frontend|ml|sandbox)/'
if ($files | Where-Object { $_ -cnotmatch $approvedRoot }) { throw 'Unexpected source path. Review the inventory first.' }
$files
foreach ($relative in $files) {
  $target = Join-Path $checkout $relative
  New-Item -ItemType Directory -Force (Split-Path -Parent $target) | Out-Null
  Copy-Item -LiteralPath (Join-Path $prepared $relative) -Destination $target
}
Set-Location -LiteralPath $checkout
git remote -v
git status --short --branch --untracked-files=all
$copied = @(git -c core.quotePath=false ls-files --others --exclude-standard)
if (Compare-Object $files $copied) { throw 'Copied inventory differs from the reviewed source' }
~~~

Review the inventory and current ignore rules before approving publication. The local audit included `.env.example`, model and archived evaluation artifacts, the RAG index, Alembic revisions, the frontend lockfile and the Render files. It found no private-key or production-token patterns in the publishable files. The database URI matches were fictional credentials in the deployment tests.

After reviewing the files and approving publication, stage the explicit list in the actual checkout. These commands are for a later approved push.

~~~powershell
git add -- $files
git diff --cached --check
git diff --cached --stat
git commit -m "Publish SchemaPilot with its Render deployment configuration"
git push -u origin main
~~~

## Configure the Render Dashboard after approval

1. In Render, select **New** and then **Blueprint**. Connect your existing GitHub account and grant Render's repository integration access to the existing SchemaPilot repository.
2. Select that repository, choose the approved `main` branch, and use render.yaml at the repository root.
3. Review the preview for one Docker web service and one private Postgres database. Confirm the region, names, plans and whether Render detects pre-existing resources. The first **Deploy Blueprint** or **Apply** action starts creating and deploying resources.
4. In the web service, open **Environment**. Keep the Blueprint-provided variables and add the optional settings below when needed. Save a provider's complete group together. Render's GitHub repository connection is independent of the optional GitHub App inside SchemaPilot.
5. After deployment approval, open the service's **Events** and **Logs**. Confirm the image build and Alembic startup completed, then open the assigned service URL. Check /api/v1/health/live and /api/v1/health/ready, register a fictional test account, import demo or fictional SQL, refresh to confirm the session, and check that unavailable integrations report their actual status. Review the service's **Metrics** during the intended upload and report workloads. For subsequent releases, review the commit and trigger a manual deploy. [Render Blueprint setup](https://render.com/docs/infrastructure-as-code)

| Environment variables | Where to set them |
| --- | --- |
| DATABASE_URL | Blueprint supplies a private Render Postgres connection string. Keep it server-side. |
| APP_ENVIRONMENT, RENDER_DEPLOYMENT, RENDER_RUN_MIGRATIONS, AUTH_COOKIE_SECURE, POSTGRES_SSLMODE | Blueprint sets production, true, true, true and require. |
| PORT, RENDER_EXTERNAL_URL | Render supplies these. The startup port defaults to 10000 locally. |
| POSTGRES_POOL_SIZE, POSTGRES_MAX_OVERFLOW, INGEST_USER_MAX_BYTES, ML_EXPERIMENTAL_ENABLED | Blueprint sets 3, 2, 26214400 and false. |
| AUTH_ORIGINS | Optional. Add the exact HTTPS service origin and every approved custom HTTPS origin, comma-separated. Omit it to use RENDER_EXTERNAL_URL. |
| GROQ_API_KEY, GROQ_MODEL | Optional pair. Set the API key and exact Groq model ID only in the server-side **Environment** section. |
| GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET, GITHUB_CALLBACK_URL, GITHUB_TOKEN_KEY | Optional group. Set all four only after the App is configured. Use the exact approved HTTPS origin followed by /github/callback. |
| MIGRATION_DATABASE_URL | Optional database owner login for the same host, port and database. Allows separation from a restricted runtime login. |
| POSTGRES_SSLROOTCERT | Leave unset for the Blueprint's private Render Postgres connection. |
| SANDBOX_PROVISION_DSN, SANDBOX_EXECUTION_DSN | Leave unset. Testing requires separate verified sandbox infrastructure and a different deployment configuration. |

## Verify the Groq connection

The investigation screen checks the configured ID against Groq's active model catalog. It sends no project evidence during the check. A listed model confirms the catalog lookup succeeded. A completion can still be rejected by project or organization permissions or rate limits. [Model catalog](https://console.groq.com/docs/models) · [Model permissions](https://console.groq.com/docs/model-permissions)

From the project root in an interactive PowerShell terminal with the backend dependencies installed, run the following. The script uses an existing process-scoped `GROQ_API_KEY` or prompts for the key with input hidden. Enter the key only at that prompt. The catalog command lists model IDs. The optional chat command requests one structured completion from each GPT-OSS model using fictional data and validates the output against the same schema and evidence rules as SchemaPilot. Both commands bypass the application and its database.

~~~powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe deploy/check_groq.py
.\.venv\Scripts\python.exe deploy/check_groq.py --chat
~~~

If Groq rejects the API key, check the value in the service's **Environment** settings. If it denies permission, check model permissions in the key's Groq project and organization. If the model is absent from the active catalog, choose an exact listed ID. Timeouts and rate limits warrant retrying after the service recovers or the limit resets. The diagnostic prints neither provider response bodies nor the key.

The fictional chat diagnostic runs SQL extraction, schema comparison, deterministic risk assessment, public documentation retrieval, the production Groq request, and the same response validation and correction code as the web app. It uses no existing application data. If validation fails, look for `investigation_validation_failed` in diagnostic output or service logs. The event reports the attempt number, section, and rejection category. Prompts, raw responses, links, evidence values, repository content, and credentials stay out of that event. A correction resends the same anonymized evidence at most once. Failed attempts appear as metadata-only entries in saved history.

## Hosting assessment

The December 18, 2026 local production-image smoke test used PostgreSQL 17.12 on a private Docker network and a web container with 512 MiB RAM, no extra swap, and half a CPU. Alembic applied all seven revisions to a clean database. Readiness returned HTTP 200, and a separate database query confirmed revision `0007_reports_workspace` and PostgreSQL TLS 1.3. The Linux web process used 128.0 MiB RSS at readiness and reached 155.5 MiB peak RSS during the smoke test. The container-wide peak was 176.7 MiB, including the smoke-test client and verification processes. Requests covered static assets, authentication and origin enforcement, an idempotent fictional demo, deterministic assessment and draft validation, four concurrent reads, and archived ML PDF generation. Sandbox simulation reported unavailable with no SQL execution. Experimental inference was unavailable, and archived evaluations remained accessible.

The Docker image was 93,285,662 bytes as reported by Docker. The independent clean React build was 1,409,280 bytes across 28 files. The fresh PostgreSQL database used 8,500,915 bytes after the smoke test. This workload fit within the free web instance's memory limit. Verify Render cold starts, the public HTTPS proxy, and sustained workloads such as concurrent uploads and report exports on the approved staging deployment.

The backend regression on isolated PostgreSQL 18 passed 132 tests. Three dedicated sandbox tests were skipped and two scikit-learn solver-option warnings were reported. A read-only probe of the earlier test cluster reproduced password authentication failure with the original settings once the database was running. The database suites passed with the isolated fixture's working connection settings. The frontend Vitest suite passed all 11 tests.

The free service is suitable for a short, low-traffic demonstration. It has 512 MB RAM, sleeps after 15 minutes idle, shares 750 free instance hours per workspace each month, and allows no persistent disk. The free Postgres database has 1 GB and expires after 30 days. SchemaPilot stores uploaded source bytes in PostgreSQL, so the deployment needs no web-service disk. The public profile caps imported files at 25 MiB per account and permits five pooled connections per process. Source files, database revisions, indexes and WAL all contribute to storage consumption. Free-tier fit under sustained public load remains a hosting verification step. [Render free-tier limits](https://render.com/docs/free)

For ongoing public availability, choose an always-on web instance and a nonexpiring paid database. At the time of preparation, Render listed a 512 MB web instance at $7/month and entry Postgres compute at $6/month, before database storage and usage charges. Confirm actual storage selected by the plan and current pricing in the Dashboard. A 2 GB web tier and a separate sandbox host are separate capacity decisions. The paid pre-deploy hook can run python /srv/render_start.py migrate. In that case set RENDER_RUN_MIGRATIONS=false and consider a separate migration login and limited runtime role. Back up the database before upgrades. [Render pricing](https://render.com/pricing) · [Pre-deploy command](https://render.com/docs/deploys)
