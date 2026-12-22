# Credence Smart Lending 2.0

Local research platform for simulated credit. Use synthetic identities and files only.
The deployed classifier learns synthetic outcomes. Its scores have no real-world validation.

## Credence frontend

Open the API root in Chrome. The compiled frontend and local video are included in
public. After changing frontend/main.jsx, frontend/pages or the styles, run
npm run build and refresh. The frontend and API share one origin.

- Use #/register for a synthetic borrower or lender. The role cards on #/login
  can check an expected workspace. Automatic role works for all accounts,
  including administrators and auditors. Only the server assigns access.
  Remember email stores the address in this browser until cleared on sign-in.
- In New application, Preview AI assessment calls POST /applications/preview
  using unsaved form values and existing obligations. Only submission saves
  the profile and application. A preview may change if terms or debts change.
- Fraud alerts lists underwriting policy flags for review. These flags are
  not findings of fraud. A verified lender can request one sample at a time
  before a decision using POST /applications/{id}/request-info. The request
  appears in the ledger and application details. Refresh to see new activity.
  The next document upload answers the open request. The lender reviews its
  contents manually. Only upload synthetic files.
- Use the application selector in AI assessment, Repayments, Documents or
  Loan passport to switch records. Open full application for decisions,
  signing, funding and verification. Lists show up to 100 recent records.

## Fresh install

Use Python 3.12+, MySQL 8.0 and Node 24. Work in the extracted project root.
In MySQL create a new, empty schema and select it before importing the base tables.

    CREATE DATABASE smart_lending CHARACTER SET utf8mb4;
    USE smart_lending;
    SOURCE schema.sql

The SOURCE command runs inside the mysql client started from the project root.
In Workbench open schema.sql and execute it with smart_lending selected.
Never reimport this schema over an existing database.

In PowerShell run

    python -m venv venv
    .\venv\Scripts\Activate.ps1
    python -m pip install -r requirements.txt -r requirements-dev.txt
    npm.cmd ci --ignore-scripts
    npm.cmd run build
    Copy-Item .env.example .env
    python -c "import secrets; print(secrets.token_urlsafe(48))"

Edit .env with your MySQL setup credentials and use the generated value for JWT_SECRET.
Set DEMO_MAIL=true for the local synthetic demo. Set REQUIRE_KYC=true.
The installer needs DDL, TRIGGER, CREATE USER and GRANT privileges on local MySQL.

    python setup_demo.py
    python runtime_user.py
    npm.cmd run chain

Keep the chain running. In a second activated terminal, run the deployment once
and start the server. Subsequent runs reuse the existing registry.

    python deploy_registry.py
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

Open http://127.0.0.1:8000. The interactive docs and public OpenAPI schema are disabled.
The server reads the restricted credentials from .local/runtime.env when provisioned.
Protect .env and .local with OS permissions. In a separate deployment remove the
installer credentials from the server entirely and provide restricted DB_USER and
DB_PASSWORD through the environment. Run migrations separately with installer privileges.

## Upgrade

Stop writers, back up MySQL and .local, review existing records, update dependencies,
configure .env and rebuild the frontend. Run python upgrade_lending.py then
python audit_baseline.py. Run python runtime_user.py once if .local/runtime.env
does not exist. Start the API. Legacy loans retain their existing risk results.
The baseline trusts the historical rows at upgrade time. It cannot recover missing
historical evidence. Old access tokens expire upon upgrade.
The upgraded Solidity registry enforces installment amounts and signature order. Preserve the
old registry files and chain. Verify their last anchored prefix before migration.
Run python deploy_registry.py on the intended chain once. It reads the current verified
ledger, whitelists pre-upgrade approval hashes and writes .local/registry-finance.json.
Existing funded loans continue without retrospective signatures. For old approvals
the lender must use Prepare agreement before signing. Credentials issued before
upgrade have a one-year grace period, with the original signature unchanged. Keep
.local/documents.key safe. Loss makes encrypted agreements and new uploads unreadable.

## Email and mandatory MFA

New users click Send email code, enter the eight-digit code and choose a password
of 12?64 characters with at least six distinct characters and at most 72 UTF-8 bytes.
Scan the QR code, confirm a fresh six-digit TOTP, then store the eight recovery
codes separately. Accounts with no authenticator use Send code for first setup
on the sign-in screen, entering the eight-digit code in the authenticator field.
Enrollment and email codes expire after ten minutes. Do not share codes or QR images.
Existing enrolled users sign in with their password and a fresh authenticator code.
A single-use recovery code starts replacement enrollment. Sign out revokes all sessions.
Changing the password invalidates existing tokens. Forgot password requires
an email code and the current authenticator. The local provisioned password files
are initial credentials and are not updated by an online reset.

DEMO_MAIL=true enables a local mailbox for addresses ending in .test.
The reserved pre-provisioned @local.demo accounts always use the local mailbox.
On the private server console after requesting a code, for example run

    python mailbox.py issuer@local.demo
    python mailbox.py auditor@local.demo
    python mailbox.py borrower@example.test

Only the operator of a trusted demo machine should have filesystem access.
These mock mailboxes do not prove external email ownership. For normal addresses
configure SMTP_HOST, SMTP_PORT, SMTP_FROM, SMTP_USER and SMTP_PASSWORD with STARTTLS.
With DEMO_MAIL=false, configure independent issuers before accepting applications.
The app has no default outbound mail provider. Serve through HTTPS outside loopback.
Attempt limits use a shared local SQLite file. Multi-host deployments need shared limits.
Trusted reverse proxies must supply a verified client IP.

Back up .local/authenticator.key separately with restricted access. Set AUTH_KEY_BACKUP
to an absolute path to a protected copy for cold starts. A cached key survives a missing
file until restart. Restore the original file before migrations. If all copies are lost,
stop the service, preserve a backup, provision a new key only after confirming total loss,
and individually verify ownership outside the app before running
python recover_mfa.py EMAIL --verified-owner for each affected account.
Require fresh email verification and enrollment. Old codes cannot be recovered.

## Checks

    python -m pytest -q
    python qa/run.py

The second command requires Chrome and local MySQL admin access. It creates a temporary
database, restricted user, isolated API and Hardhat node on ports 18081 and 18546.
It exercises concurrent requests, tampering, overdue handling, the API and Chrome.
It removes its test database and user on completion. Logs and private test fixtures
remain under .local/qa-*. Run only on a trusted development machine.
For standalone demos set TEST_ADMIN_TOTP and TEST_AUDITOR_TOTP only with disposable
test seeds or enter fresh codes interactively. Never share these variables.

## Risk and verification

External monthly debt excludes debts already on the platform. The server adds pending
platform installments and uses observed late and missed payments. A self-reported
on-time history cannot erase missed installments. Each application captures the
model inputs and policy version with an inputs_hash ledger entry. Authorized parties
can inspect GET /applications/{id}/evidence. The model uses interest-inclusive EMI.
Approval and disbursement check the interest-inclusive installment. The demo blocks
a payment above 50% of income, debt above 70%, or combined commitments reaching income.
These are demonstration thresholds. The risk band includes policy overrides.
The model probability can saturate outside training bounds. Review the accompanying flags.
Five applications per borrower are allowed per rolling day.

For independent verification set ISSUER_PUBLIC_KEY and PROFILE_PUBLIC_KEY to separate
Ed25519 public keys encoded as hex. Keep private keys outside the server.
GET /identity/claim and GET /profile/claim return exact UTF-8 payloads for an independent
issuer to validate and sign. Submit the 128-character hex signatures to /identity/verify
and PUT /profile (attestation field). The admin issuance route is disabled for external
KYC. Signed profiles are required for funding and approval outside the local demo.
No government, employment or credit bureau connection is bundled.

GET /ledger/reconcile compares wallets, transactions, applications, risk assessments,
loans and installments with the latest committed row digests for admins and auditors.
The ledger blocks updates and deletes via triggers. Public verification is throttled
and cached by head for 15 seconds. Document checks verify the matching event and
file digest. Run a full audit and independent checkpoint comparison for chain integrity.

Run one maintenance worker after deploying the registry

    python maintenance.py --loop

It runs every five minutes, marks unpaid installments 90 days past due as MISSED,
defaults their loans, repairs fully paid REPAYING loans, and leaves anchoring to the API. Pass --sync for standalone anchoring.
Without --loop it runs once. Without --sync it performs only loan maintenance.
Use a persistent, private EVM node under separate control for durable anchors.
Set REGISTRY_RPC, REGISTRY_CHAIN_ID and REGISTRY_FILE in the service environment.
The configured provider must authorize the first signer. Never expose unlocked RPC
or use real funds. Only the local Hardhat chain supports the workflow demonstration.

## Review walkthrough

1. Register fictional borrower and lender accounts in separate browser sessions.
   Use the mailbox and TOTP steps above. Sign in as issuer@local.demo using
   .local/admin-password and follow the same first enrollment procedure.
2. In Users enter a unique synthetic identity reference such as DEMO-B1234 and
   DEMO-L1234 for each participant. Duplicate references are rejected. Never
   enter real identity numbers. Issue each proof and let each participant confirm
   their own proof from Overview. Expand Identity certificate to see the issuer,
   expiration and signature. Compare Check proof with Test modified proof.
   Administrators can revoke a proof. Reissue after manual review. In external
   issuer mode POST /identity/{id}/renew after revocation before signing a new claim.
3. Borrower submits a product or custom request. Review the predicted probability,
   financial breakdown and policy warnings. Upload a synthetic attachment before a
   decision. Verify the digest, retrieve the original and retrieve a replica.
4. Verified lender reviews the application, supporting document and AI assessment.
   A rejection needs a reason. Approval creates an encrypted agreement PDF.
   Download it, expand the schedule and choose Sign and offer terms.
5. Borrower refreshes Loan details and chooses Accept and sign or Decline terms.
   Declining ends the application. Signing binds the participant ID, role, loan ID
   and PDF digest using browser-generated P-256 keys. The authenticated session
   ties the one-use key to the account. This demonstrates electronic consent,
   without a government-backed signature. The signed receipt has a separate CID.
6. Lender refreshes, tops up the simulated wallet and disburses. Both signatures,
   the PDF and receipt are checked again. Borrower pays the next exact installment.
   Reminders appear on Overview for payments overdue or due within seven days.
   Download a closure certificate after the last payment.
7. Admin and auditor can download the audit report. Open Verify records to see
   pending and confirmed events, contract balances, block numbers and transaction
   hashes. Simulate ledger tampering compares original and edited hashes in memory.
   Auditor access excludes private document downloads. Sign in as auditor@local.demo
   using .local/auditor-password for first setup.

## Storage

Supporting files, PDF agreements and receipt manifests are encrypted with Fernet
before writing UnixFS data. One local Node process stores ciphertext in
.local/blocks. A second process writes an independent blockstore at .local/replica.
Set IPFS_MIRROR in the server process environment to select a separate mounted
volume. Both copies must yield the same CID. Default reads fail over to the replica.
GET /documents/{id}?replica=true selects only the second store. This is a local
replication test. Both processes share a failure domain on one machine. No public
IPFS pinning is enabled. Legacy attachments retain their original format and CID.

## Principal, interest and early closure

For an existing local installation run `python upgrade_payoff.py` from the project
root with the local chain running. It extends the repayment status enum, verifies
the existing ledger and stages a new local registry before switching deployments.
The old registry file is backed up. Fresh installs use schema.sql and deploy_registry.py.

The lender disburses the principal only. Both dashboards show scheduled interest,
the principal and interest in each EMI, and the principal still outstanding.
After at least one full EMI, borrowers can use **Repayments ? Pay in full and close**
before the next due date. Pay any due installments first. In this simulation,
all remaining scheduled interest is waived with no daily accrual. The lender
receives the remaining principal plus 3% of that principal rounded to paise.
The fee may exceed the waived interest. Compare the quote to the remaining EMIs.

POST /loans/{id}/payoff accepts the quoted amount and paid_count. The server
locks and recomputes the loan before transferring funds. One REPAYMENT transaction
covers the early closure. Remaining schedule rows become SETTLED with the fee
allocated once to the first settled row. The original signed PDF remains unchanged.
Existing loans can opt into this demo offer. New agreements include the fee terms.

## Smart contract and chain

The API checks for new committed events every five seconds and synchronizes in
batches of up to 75. Set AUTO_ANCHOR=false in the process environment to disable.
Manual sync and the independent maintenance worker are available. Python handles
the MySQL transfer. Solidity checks the state transitions, agreement digest, EMI,
transferred amount, available simulated funds, installments and outstanding balance
when the events are anchored. Per-loan cash entries reflect wallet snapshots from
the trusted issuer. A failed checkpoint leaves changes pending in MySQL. Compare
against /blockchain/verify and /ledger/reconcile before relying on a checkpoint.

Contract demo deploys an isolated test instance and performs seven successful
transactions and six blocked calls including insufficient funds, overpayment and
funding before acceptance. The admin can run it on chain 31337. All amounts are
integer paise and annual rates are basis points.

npm run chain uses Anvil on loopback and snapshots state to .local/evm.json every
five seconds. Allow a snapshot to finish before stopping. Keep the registry file
and state together. A snapshot preserves contract state but a node can still
lose historical receipt logs. Alternatively run npx hardhat node on port 8545
for a disposable demo. Only run one node per port. Keep unlocked test accounts
private. New chains require a separate registry file and a reviewed migration.
Resetting a chain cannot establish the integrity of old records.

## Model and validation

Run python train_risk.py to regenerate the 25,000-row synthetic CSV and the
20,000-row training export. The script trains 200 gradient-boosted stumps with
twelve features, including principal, term, annual rate, actual EMI, EMI burden
and FOIR. The seven-input model is archived in app/risk_model_v2.json.
Custom requests use 12% until the lender quotes a rate. Different final rates
trigger reassessment. Product requests use the agreed rate from submission.
The backend computes EMI in Decimal and adjusts the last payment for rounding.

A separate 5,000-row validation set (seed 44) sets the low boundary at the tenth
percentile of default scores and the high boundary at the ninetieth percentile of
non-default scores. The policy targets are illustrative. The resulting cutoffs
are about 18.04% and 44.16%. An untouched 5,000-row synthetic test set measures
ranking. No observed borrower performance is implied. Run python evaluate_risk.py
for the independent comparison report. The model comparisons in the report
retain fixed 20% and 50% reference thresholds. Use datasets/outcomes_template.csv
with an independent cohort of de-identified, observed outcomes and run
python validate_outcomes.py PATH_TO_FILE to evaluate the frozen model.
The script checks the schema but cannot establish source provenance or independence.

Optional research sources and original data exports remain separate from the
application ZIP. Read datasets/README.md for provenance and licensing. The UCI
benchmark requires datasets/uci_original.xls and is skipped when it is absent.
Its independently trained models cannot validate this application's twelve inputs.

## Interface

FastAPI serves public/ at the root. After editing frontend/ run npm.cmd run build.
Refresh after changes. Web Crypto signing requires localhost or HTTPS. Running demo_flow.py
or browser-test.mjs separately adds synthetic records. For isolated validation use
python qa/run.py as documented above.
#   m i c r o - l o a n s  
 #   m i c r o - l o a n s  
 