# Credence 2.0 verification

The review workflow is documented in README.md. Run python -m pytest -q for
isolated tests and python qa/run.py for the MySQL, browser and contract suite.
The integration suite exercises 15 simultaneous registrations, eight funding
attempts, ten concurrent payments against six installments and one closure.
It includes altered signatures, borrower decline, PDF downloads, default
processing, duplicate identity references, document replica reads and revocation.

Use synthetic data only. Shared local issuer and mailbox modes rely on file
permissions. A local identity reference cannot prove a real identity. Account
control binds the browser-generated signing key to a loan action. This project
does not transfer real funds. A local replica and local snapshots still require
off-host backup. The model has synthetic validation only. Use the separate
observed-outcomes evaluator before making empirical claims.
