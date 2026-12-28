# Yugma

Explore the Olist e-commerce snapshot with MySQL and Pandas. In a local working copy, read `Docs/AGENT_MEMORY.md` first if available. Working notes and mockups stay private.

## Run locally

Use Docker Compose v2, Python 3.13 and PowerShell 7 on Windows. The first command downloads and verifies the [public Olist snapshot](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce). The startup script creates random development credentials encrypted for your Windows account outside the repository. Keep those credentials for the lifetime of the database volume.

```powershell
python scripts/dataset.py
./scripts/local.ps1 build
./scripts/local.ps1 up -d --no-build
```

Open [Yugma](http://localhost:3000). For a new account, configure Google sign-in or SMTP as described below. After the initial build, double-click `Start-Yugma.cmd` on Windows to start Docker Desktop and reopen the app. Stop services with `./scripts/local.ps1 down`. On other platforms export independent random 64-character hex values for MYSQL_ROOT_PASSWORD, ANALYTICS_PASSWORD, APP_PASSWORD, JWT_SECRET and MCP_SECRET, then use `docker compose` in place of the PowerShell wrapper. Keep these values in a secret manager. Use a separate Compose project with SAMPLE_DATA=true for synthetic fixtures. Only the HTTP loopback sample without SMTP permits offline signup with @example.org addresses. Windows MySQL80 disables this exception.

## Windows MySQL80

The default Compose stack provisions an isolated MySQL 8.4 instance for development and CI. To use an existing Windows MySQL 8.0 installation on port 3306, install Git for Windows, prepare a Python 3.13 virtual environment at `.venv` with the locked requirements, and create a local `yugma-admin` login path with MySQL Config Editor. Run `./scripts/local.ps1 setup-windows` once before bringing up the stack. This command checks for naming conflicts, creates yugma_accounts, yugma_clean and yugma_corrupt, and creates three localhost-only TLS users. The service uses the MySQL installer's private certificate authority over Docker Desktop's host connection. The administrator login stays on the host. The public certificate file in the Windows user's local Yugma directory selects `compose.windows.yml` on subsequent runs.

For a one-time import from the original Yugma PostgreSQL container, initialize MySQL with `./scripts/local.ps1 run --rm --no-deps init` and keep the destination empty. Run `./scripts/local.ps1 migrate` for an in-memory comparison with automatic rollback. Use `./scripts/local.ps1 migrate --commit` during a quiet period before switching the app. The copy verifies stored fields, checks the source again and leaves the old volume intact. Existing passwords remain valid. Sign in again because reset links and sessions do not migrate. Store and retire backup copies according to your retention requirements.

## Try the workspace

1. Select **Top 5 products in 2018**. Switch between Chart and Data to see full anonymized product IDs, units and item revenue. Try **What about 2017?** in the same conversation.
2. Ask **Top product yesterday?** and pick a historical sales date. The picker starts on November 24, 2017 as an example. Sales span September 4, 2016 through September 3, 2018, with gaps.
3. Try **Revenue by state, Q3** or **Late delivery %, Nov** and choose a year. Periods filter by purchase date. **Most 1-star categories** counts distinct orders with a one-star review in each category. An order may belong to multiple categories.
4. Inspect SQL and Pandas, copy the answer or flag it. Open Dashboard and select a question to restore the conversation. The selected answer and up to 99 other recent turns are available on refresh. Follow-ups use the most recent verified question in that thread in the current login session.
5. In Settings, edit your profile, choose a theme, change your password or hide generated code by default. The file button in chat loads a question from a small local text file.

In **Recents**, use the three-dot menu to pin, rename or delete a conversation. Pinned conversations appear first. Deleting a conversation also removes its questions from Dashboard. **Settings → Delete account** requires the exact word `DELETE` in a confirmation dialog.

## How it works

Next.js serves the public pages and authenticated workspace. A same-origin proxy forwards API requests to FastAPI. Session cookies, Argon2 password hashes, database-backed token buckets, and account-scoped queries with composite foreign keys protect private history. The public Olist snapshot is shared. Analytics run in a separate MCP service with a SELECT-only role. The worker supports a finite Pandas vocabulary and runs in a resource-limited Linux subprocess with a syscall allowlist. Oversized results are rejected before comparison.

In local mode, a deterministic parser supplies a common interpretation to the SQL and Pandas compilers. The optional frontier adapter requests separate plans. LangGraph checks the ordered results and each part of a comparison. Unresolved results expose both paths. Agreement cannot detect a shared misunderstanding or bad source data. The historical dataset covers 2016–2018. Revenue means the gross sum of item prices, excluding freight, across statuses unless filtered.

The English catalog supports counts, revenue, shipping, payments, ratings, price and late deliveries. Try the suggested questions. The local parser does not provide general language understanding. Training, multilingual quality claims and model hosting are outside this implementation. Candidate examples are generated and require human review.

## Configuration

See `.env.example` for optional integrations. The default local mode makes no inference calls. Only set FRONTIER_MODEL (dated Claude identifier) and FRONTIER_KEY to enable external processing. Set current per-million token prices for cost accounting. Use a separate TRACE_API_KEY for optional operational metrics. Keep automatic LangSmith tracing off. Google login uses the callback /api/google/callback. Password recovery requires SMTP over TLS. Use an HTTPS PUBLIC_ORIGIN in production.

DATASET selects clean or corrupt. MAX_REPAIRS defaults to 2 and is capped at 3. NUMERIC_TOLERANCE defaults to 0.005 absolute. MAX_ROWS limits returned groups, default 100. QUERY_TIMEOUT_MS defaults to 8000. These are initial settings pending evaluation.

### Sign-in, email verification and password reset

On upgrades, apply the additive `CREATE TABLE IF NOT EXISTS` statements for `signup_tokens` and `password_history` in [accounts.sql](data/scripts/accounts.sql) to `yugma_accounts` before enabling new registrations. The initial loader creates both tables on fresh installations. Existing accounts retain their login method and password.

With SMTP configured, enter your address at [signup](http://localhost:3000/signup) and request a link. Open the newest **Verify your Yugma email** message within 15 minutes on this PC. Enter the same address and choose a password. Signup, change and reset accept 8 to 128 characters and reject common patterns. Existing users can still sign in with a shorter password and change it in Settings. For public password-only sign-in, the [NIST guidelines](https://pages.nist.gov/800-63-4/sp800-63b.html) specify a 15-character minimum. Google-only accounts continue to use Google for sign-in and recovery.

Use the eye button in each password field to show or hide that entry. Passwords start hidden and are hidden again on submission. Signup and Forgot password ask for an email address first. Their password fields appear after you open the verification or reset link.

Under **Settings → Security → Change password**, errors appear beside the affected field. Both Settings and Forgot password reject your current password and the previous three. For example, after A → B → C → D, A remains blocked. After switching to E, A is eligible again. Failed attempts do not advance history. The database keeps at most three previous Argon2 hashes per user. Deleting the account also deletes that history. Existing passwords still work, and history accumulates from the first change after the upgrade. Log out under **Settings → Security → Current session** to end just this session.

If **Try again in …** appears, your password has not changed. Wait for **Save changes** to return, then submit again with the last password that worked. Yugma never retries automatically. A successful change closes the form and confirms that other sessions were signed out.

**Google sign-in.** The [login](http://localhost:3000/login) and [signup](http://localhost:3000/signup) pages share the **Continue with Google** button. It displays Google's [official multicolor G](https://developers.google.com/identity/branding-guidelines) from a local asset. Signup requires accepting the terms before continuing to Google.

Create a [Google OAuth web client](https://console.cloud.google.com/auth/clients) with the exact redirect URI `http://localhost:3000/api/google/callback`. If the app is in testing, add the intended test users. Keep the downloaded JSON outside the repository. With Yugma running, open PowerShell 7 in the project folder and run the following command using your downloaded file.

```powershell
./scripts/configure.ps1 -GoogleClientFile "C:\path\to\client.json"
```

**Verification and reset emails through Gmail.** Configure the sender in the Google Account that owns the mailbox. Google Cloud OAuth clients handle sign-in separately.

1. Select the sender account and enable [2-Step Verification](https://myaccount.google.com/signinoptions/two-step-verification).
2. Open [App Passwords](https://myaccount.google.com/apppasswords) for that same account. If Google asks you to verify your identity with a six-digit Authenticator code, enter it on Google's sign-in page only.
3. On the App Passwords page, name the app `Yugma`, click **Create** and copy the 16-character app password. The spaces between groups are fine. If the option is missing, see [Google's eligibility guidance](https://support.google.com/accounts/answer/185833).
4. Replace the example sender below with your Gmail address. Enter the app password only at the hidden prompt. Keep passwords out of commands, chat and source control.

```powershell
./scripts/configure.ps1 -GmailAddress "your-sender@gmail.com"
```

The command uses [Gmail SMTP](https://developers.google.com/workspace/gmail/imap/imap-smtp) at `smtp.gmail.com` with implicit TLS on port 465. It checks the login without sending a message. For another provider, run `./scripts/configure.ps1 -Smtp` and enter the host, username, verified sender and app password for a server supporting implicit TLS on port 465.

Each command encrypts settings with Windows DPAPI and restarts the API. [Configuration flags](http://localhost:3000/api/options) show which credentials are present. Test [Google sign-in](http://localhost:3000/login) with a Google address that has no existing password account. Yugma uses the verified Google subject and does not link accounts by email. Production uses the HTTPS public origin and a corresponding exact Google callback URL.

To test [Forgot password](http://localhost:3000/forgot), first [create an email-and-password account](http://localhost:3000/signup) with an inbox you can access. Sign out and request a reset for the exact address you registered. Yugma returns the same confirmation for unknown addresses and Google-only accounts to protect account privacy. Only password accounts receive a message. If the form asks you to wait, retry once after the displayed interval. Open the newest link on this PC within 15 minutes. A successful reset invalidates the link and ends existing sessions. Sign in with the new password to finish the check.

## Verification

```sh
python -m pip install --require-hashes -r requirements-dev.txt
ruff check app data mcp_server scripts tests
python -m pytest -q --cov --cov-report=xml
npm ci --prefix web
npm run lint --prefix web
npm run build --prefix web
```

With the disposable stack running and Chrome installed, run `npm run test:browser --prefix web` to exercise the desktop and mobile flows. CI runs the same browser test after its API checks.

Run `python -m tests.smoke` only against an isolated test deployment. It creates temporary test accounts. Run `docker compose run --rm --no-deps mcp python -m data.scripts.check_bank` with the configured database to exercise the generated pairs. CI builds both images, uses a synthetic database and checks the API. Pull requests and main pushes check the [SonarQube Cloud project](https://sonarcloud.io/dashboard?id=Nagarohit29_Yugma) for A grades in reliability, maintainability and security and duplication strictly below 1.3%.

### Benchmarks and release

The weekly GitHub benchmark exercises the real Kaggle snapshot and its deterministic variant on separate runners. For a local repeat, start the stack and run `./scripts/local.ps1 -f docker-compose.yml -f tests/compose.yml run --rm --no-deps benchmark`. The test runs eight held-out English questions three times each. Each variant has its own reference queries. The generated pairs and the growing pool exclude those eight plans. Output includes latency, agreement, accuracy and per-tier column retrieval scores calculated directly using the Ragas ID-based precision and recall definitions. The initial local regression floors MIN_ACCURACY and MIN_AGREEMENT are 1.0. Only derived aggregate metrics are uploaded. Automatic SonarQube analysis runs on pull requests and main. The separate GitHub check rejects missing or stale results and duplication of 1.3% or higher.

The API uses one process per 1 GiB container. Four Argon2 operations can run at once, including dummy checks for unknown accounts. Recalculate the memory budget before increasing the process count. Question text stays out of operational logs. Review access and retention for old logs separately. Each rendered page uses a fresh script nonce and must bypass shared HTML caching.

CI and release scan both application runtime images with checksum-verified Grype. Any critical match or high match with an available fix blocks deployment. Review other matches with the distribution advisories. The optional Compose database image is separate from the Windows service and production database.

Production deployment is a manual main-only GitHub workflow. It requires passing CI and both benchmark jobs. Configure the production environment with reviewers, AWS_REGION, ECS_CLUSTER and DEPLOY_ROLE_ARN. Restrict OIDC trust to this repository and environment. Provide private yugma-api, yugma-mcp and yugma-web ECS services with matching container names, ECR repositories yugma-backend and yugma-web, TLS, encrypted private MySQL and runtime secret references. Grant the release role only the ECR, ECS and task role permissions those resources need. Use a separate MySQL provisioning job for the initial database import. Keep backups encrypted and versioned. Check trace errors and disagreement rates weekly. Model hosting and training are separate.

## Data attribution

Brazilian E-Commerce Public Dataset by Olist, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Use for noncommercial research with attribution. The local robustness variant changes a date column and its format and injects missing prices and duplicate items. Neither variant is distributed in this repository.
