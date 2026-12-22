CREATE TABLE `ledger` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `event_type` varchar(50) COLLATE utf8mb4_unicode_ci NOT NULL,
  `entity_type` varchar(30) COLLATE utf8mb4_unicode_ci NOT NULL,
  `entity_id` bigint unsigned NOT NULL,
  `payload` longtext COLLATE utf8mb4_unicode_ci NOT NULL,
  `prev_hash` char(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `hash` char(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `ts` decimal(20,6) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `hash` (`hash`),
  KEY `idx_ledger_entity` (`entity_type`,`entity_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `loan_products` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(80) COLLATE utf8mb4_unicode_ci NOT NULL,
  `min_amount` decimal(15,2) NOT NULL,
  `max_amount` decimal(15,2) NOT NULL,
  `min_months` smallint NOT NULL,
  `max_months` smallint NOT NULL,
  `annual_rate` decimal(5,2) NOT NULL,
  `active` tinyint(1) NOT NULL DEFAULT '1',
  `version` int NOT NULL DEFAULT '1',
  PRIMARY KEY (`id`),
  UNIQUE KEY `name` (`name`),
  CONSTRAINT `loan_products_chk_1` CHECK (((`min_amount` > 0) and (`max_amount` between `min_amount` and 1000000))),
  CONSTRAINT `loan_products_chk_2` CHECK (((`min_months` >= 1) and (`max_months` between `min_months` and 60))),
  CONSTRAINT `loan_products_chk_3` CHECK (((`annual_rate` > 0) and (`annual_rate` <= 60)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `users` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(100) COLLATE utf8mb4_unicode_ci NOT NULL,
  `email` varchar(150) COLLATE utf8mb4_unicode_ci NOT NULL,
  `password_hash` varchar(255) COLLATE utf8mb4_unicode_ci NOT NULL,
  `role` enum('borrower','lender','admin','auditor') COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'borrower',
  `public_key` char(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `kyc_payload` text COLLATE utf8mb4_unicode_ci,
  `kyc_signature` char(128) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `kyc_verified` tinyint(1) NOT NULL DEFAULT '0',
  `created_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `authenticator` text COLLATE utf8mb4_unicode_ci,
  `credential` json DEFAULT NULL,
  `subject_ref` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `email` (`email`),
  UNIQUE KEY `subject_ref` (`subject_ref`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `borrower_profiles` (
  `user_id` bigint unsigned NOT NULL,
  `monthly_income` decimal(12,2) NOT NULL,
  `monthly_debt` decimal(12,2) NOT NULL DEFAULT '0.00',
  `employment_years` decimal(4,1) NOT NULL DEFAULT '0.0',
  `bill_payment_rate` decimal(4,3) NOT NULL DEFAULT '0.000',
  `topup_regularity` decimal(4,3) NOT NULL DEFAULT '0.000',
  `savings_ratio` decimal(4,3) NOT NULL DEFAULT '0.000',
  `updated_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  `repayment_history` varchar(16) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `attestation` text COLLATE utf8mb4_unicode_ci,
  PRIMARY KEY (`user_id`),
  CONSTRAINT `fk_profile_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `loan_applications` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `borrower_id` bigint unsigned NOT NULL,
  `amount` decimal(15,2) NOT NULL,
  `tenure_months` smallint unsigned NOT NULL,
  `purpose` varchar(255) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `status` enum('APPLIED','RISK_ASSESSED','APPROVED','REJECTED','FUNDED','REPAYING','CLOSED','DEFAULTED') COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'APPLIED',
  `created_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  `product_terms` json DEFAULT NULL,
  `repayment_history` varchar(16) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_app_borrower` (`borrower_id`),
  KEY `idx_app_status` (`status`),
  CONSTRAINT `fk_app_borrower` FOREIGN KEY (`borrower_id`) REFERENCES `users` (`id`),
  CONSTRAINT `chk_app_amount` CHECK ((`amount` > 0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `wallets` (
  `user_id` bigint unsigned NOT NULL,
  `balance` decimal(15,2) NOT NULL DEFAULT '0.00',
  `updated_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`user_id`),
  CONSTRAINT `fk_wallet_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE,
  CONSTRAINT `chk_wallet_balance` CHECK ((`balance` >= 0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `documents` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `application_id` bigint unsigned NOT NULL,
  `file_name` varchar(255) COLLATE utf8mb4_unicode_ci NOT NULL,
  `file_path` varchar(500) COLLATE utf8mb4_unicode_ci NOT NULL,
  `sha256_hash` char(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `ipfs_cid` varchar(100) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `uploaded_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_doc_app` (`application_id`),
  CONSTRAINT `fk_doc_app` FOREIGN KEY (`application_id`) REFERENCES `loan_applications` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `loans` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `application_id` bigint unsigned NOT NULL,
  `borrower_id` bigint unsigned NOT NULL,
  `lender_id` bigint unsigned NOT NULL,
  `principal` decimal(15,2) NOT NULL,
  `annual_rate` decimal(5,2) NOT NULL,
  `tenure_months` smallint unsigned NOT NULL,
  `emi_amount` decimal(15,2) NOT NULL,
  `status` enum('APPROVED','REJECTED','FUNDED','REPAYING','CLOSED','DEFAULTED') COLLATE utf8mb4_unicode_ci NOT NULL,
  `decision_note` varchar(255) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `decided_at` timestamp NULL DEFAULT NULL,
  `disbursed_at` timestamp NULL DEFAULT NULL,
  `created_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `agreement` json DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `application_id` (`application_id`),
  KEY `idx_loan_borrower` (`borrower_id`),
  KEY `idx_loan_lender` (`lender_id`),
  CONSTRAINT `fk_loan_app` FOREIGN KEY (`application_id`) REFERENCES `loan_applications` (`id`),
  CONSTRAINT `fk_loan_borrower` FOREIGN KEY (`borrower_id`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_loan_lender` FOREIGN KEY (`lender_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `risk_assessments` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `application_id` bigint unsigned NOT NULL,
  `risk_score` decimal(5,4) NOT NULL,
  `risk_band` enum('LOW','MEDIUM','HIGH') COLLATE utf8mb4_unicode_ci NOT NULL,
  `recommendation` enum('APPROVE','REVIEW','REJECT') COLLATE utf8mb4_unicode_ci NOT NULL,
  `explanation_json` json NOT NULL,
  `model_version` varchar(50) COLLATE utf8mb4_unicode_ci NOT NULL,
  `created_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `inputs` json DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_risk_app` (`application_id`),
  CONSTRAINT `fk_risk_app` FOREIGN KEY (`application_id`) REFERENCES `loan_applications` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `repayments` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `loan_id` bigint unsigned NOT NULL,
  `installment_no` smallint unsigned NOT NULL,
  `due_date` date NOT NULL,
  `amount_due` decimal(15,2) NOT NULL,
  `amount_paid` decimal(15,2) NOT NULL DEFAULT '0.00',
  `status` enum('PENDING','PAID','LATE','MISSED','SETTLED') COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'PENDING',
  `paid_at` timestamp NULL DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_loan_installment` (`loan_id`,`installment_no`),
  KEY `idx_repay_due` (`due_date`,`status`),
  CONSTRAINT `fk_repay_loan` FOREIGN KEY (`loan_id`) REFERENCES `loans` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `transactions` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `from_user` bigint unsigned DEFAULT NULL,
  `to_user` bigint unsigned DEFAULT NULL,
  `amount` decimal(15,2) NOT NULL,
  `type` enum('DEPOSIT','DISBURSEMENT','REPAYMENT') COLLATE utf8mb4_unicode_ci NOT NULL,
  `loan_id` bigint unsigned DEFAULT NULL,
  `created_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `fk_tx_from` (`from_user`),
  KEY `fk_tx_to` (`to_user`),
  KEY `idx_tx_loan` (`loan_id`),
  CONSTRAINT `fk_tx_from` FOREIGN KEY (`from_user`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_tx_loan` FOREIGN KEY (`loan_id`) REFERENCES `loans` (`id`),
  CONSTRAINT `fk_tx_to` FOREIGN KEY (`to_user`) REFERENCES `users` (`id`),
  CONSTRAINT `chk_tx_amount` CHECK ((`amount` > 0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
