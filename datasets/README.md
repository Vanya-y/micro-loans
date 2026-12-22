# Credence research data

Two independent historical sources. No fabricated customer details, approvals,
repayments or outcomes. Do not join the LC and TW IDs, add currencies together,
or treat either population as representative of current Indian lending.

## Issued loans

OpenIntro, loans_full_schema, sourced from Lending Club.
https://openintrostat.github.io/openintro/reference/loans_full_schema.html
CSV mirror https://vincentarelbundock.github.io/Rdatasets/
The source field mapping is in loan_columns.csv. Identifying job titles, location
and several unused variables were omitted. No names or application credentials.

issued_loans.csv contains one record per issued US loan in January-March 2018.
loan_ref is a prefixed source row number, not a borrower identity. Monthly income
is annual income divided by 12, rounded to cents. For joint applications income
and debt-to-income refer to the primary applicant. Employment years are capped
at ten in the source. Blank values are unknown. Debt-to-income and accounts
never late use percentage points. Delinquencies count the prior two years.
The original grade is the provider's rating. Monetary amounts are US dollars.
The installment is monthly. Balance and cumulative amounts paid are observed
at the source snapshot. Status is not a final outcome for most loans.
Use for loan sizing, portfolio and repayment analysis. There are no declined
applications. Do not infer rejection, lifetime default or exact payment dates.

## Default prediction

Yeh, I. (2009). Default of Credit Card Clients. UCI Machine Learning Repository.
https://doi.org/10.24432/C55S3H | CC BY 4.0 https://creativecommons.org/licenses/by/4.0/
Adapted by selecting financial columns, renaming them, reshaping history,
prefixing IDs and creating stratified random partitions.

credit_train.csv, credit_calibration.csv and credit_test.csv match the Taiwan
benchmark split in evaluate_risk.py. Fit on train, fit probability calibration
on calibration, and reserve test for evaluation. Exclude account_ref and
default_next_month from model inputs. Target 1 means recorded next-month
default, 0 means no default that month. No demographic fields are included.
The 19 input columns are credit limit, six status codes, six statement amounts
and six payments in the original order. Suffix 1 is September 2005 and 6 is
April 2005. Monetary values use Taiwan dollars. Preserve signed balances.
Positive status values indicate payment delay. Keep non-positive codes as
source categories, without recoding them as missed payments.
monthly_history.csv is a chronological long view of the same six months.
It has no target. Keep all rows per account in the same split. Never count
these rows as independent clients. The split is random, not a future cohort.

## Project use

These records cannot directly replace the twelve-input Credence scoring model.
For example mobile recharge regularity and utility payment rates are absent.
No missing features were invented. Neither dataset was imported into MySQL.
With the project development dependencies installed run
python build_datasets.py to reproduce the CSVs from checksum-verified sources.

## Distribution and attribution

OpenIntro publishes loans_full_schema using Lending Club data. Credit the
original provider and OpenIntro. The mirror alone does not grant a new license.
No specific redistribution license for the underlying Lending Club rows has
been established here. Obtain permission or verify upstream terms before reuse.
The application ZIP omits raw sources and generated data tables. For optional
offline evaluation place the original UCI XLS at datasets/uci_original.xls.
For research CSV generation also supply datasets/lending_club_original.csv.
Live scoring loads only app/risk_model.json.
