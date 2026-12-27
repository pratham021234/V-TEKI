# RiskRadar — Data Dictionary

Complete schema reference for all five synthetic source CSV datasets produced by `scripts/generate_data.py` (`seed=42`, dataset version `1.0.0`).

All identities, emails (`@example.test`), phones (`+62811...`), IP addresses (`10.x.x.x` / `198.51.100.x`), and merchants are **100% synthetic**.

---

## 1. `customers.csv`

- **Primary key**: `customer_id`
- **Clean target count**: 300 (`302` raw rows including 2 injected invalid rows)
- **Date range**: Account creation `2026-08-01` – `2026-10-28` UTC

| Column | Type | Required | Description |
| --- | --- | :---: | --- |
| `customer_id` | string | Yes | Unique customer identifier (`CUST-1001` .. `CUST-1300`) |
| `full_name` | string | Yes | Synthetic display name (`Synthetic User NNN`) |
| `email` | string | Yes | Synthetic test address (`userNNN@example.test`) |
| `phone` | string | Yes | Synthetic placeholder phone (`+6281100NNNNN`) |
| `account_created_at` | UTC timestamp | Yes | Account registration timestamp |
| `account_status` | enum | Yes | `active`, `restricted`, `dormant`, `closed` |
| `legacy_blocked` | boolean | Yes | Historical operational block flag (**NOT** ground-truth fraud; contributes 0 risk points) |
| `country` | string | Yes | ISO-2 country code (`ID`) |
| `created_at` | UTC timestamp | Yes | Record creation timestamp |

---

## 2. `devices.csv`

- **Primary key**: `device_id`
- **Clean target count**: 450 (`456` raw rows: 450 valid + 6 invalid)
- **Date range**: `2026-09-01` – `2026-10-31` UTC

| Column | Type | Required | Description |
| --- | --- | :---: | --- |
| `device_id` | string | Yes | Unique device record identifier (`DEV-NNNN`) |
| `customer_id` | string (FK) | Yes | Owning customer identifier (`customers.customer_id`) |
| `device_fingerprint` | string | Yes | Fingerprint token; intentionally shared across family pairs & suspicious rings |
| `device_type` | string | Yes | `Android`, `iOS`, or `Web` |
| `first_seen_at` | UTC timestamp | Yes | First observed timestamp (must be `<= last_seen_at`) |
| `last_seen_at` | UTC timestamp | Yes | Most recently observed timestamp |
| `is_emulator` | boolean | Yes | Synthetic emulator flag (`true` / `false`) |

---

## 3. `login_events.csv`

- **Primary key**: `event_id`
- **Clean target count**: 3,000 (`3,101` raw rows: 3,000 valid + 45 duplicates + 56 invalid)
- **Date range**: `2026-09-01` – `2026-10-31` UTC

| Column | Type | Required | Description |
| --- | --- | :---: | --- |
| `event_id` | string | Yes | Unique login event identifier (`LOGIN-NNNNN`) |
| `customer_id` | string (FK) | Yes | Customer attempting login |
| `device_id` | string (FK) | Yes | Device used for login |
| `event_type` | string | Yes | Event category (`login`) |
| `event_timestamp` | UTC timestamp | Yes | Instant of login attempt (raw file includes mixed valid formats & invalid strings) |
| `login_status` | enum | Yes | Normalized to `success` or `failed` |
| `ip_address` | string | Yes | Synthetic RFC-1918 / RFC-5737 IP address |
| `location` | string | Yes | Synthetic city label (`Jakarta`, `Bandung`, etc.) |

---

## 4. `transactions.csv`

- **Primary key**: `transaction_id`
- **Clean target count**: 2,500 (`2,605` raw rows: 2,500 valid + 40 duplicates + 65 invalid)
- **Date range**: `2026-09-01` – `2026-10-31` UTC

| Column | Type | Required | Description |
| --- | --- | :---: | --- |
| `transaction_id` | string | Yes | Unique transaction identifier (`TXN-NNNNN`) |
| `customer_id` | string (FK) | Yes | Transacting customer |
| `device_id` | string (FK) | Yes | Device used for transaction |
| `transaction_timestamp` | UTC timestamp | Yes | Instant of transaction (raw file includes mixed valid formats & invalid strings) |
| `transaction_type` | enum | Yes | `top_up`, `transfer`, `wallet_purchase`, `withdrawal` |
| `amount` | decimal (`Numeric(18, 2)`) | Yes | Positive transaction amount (invalid rows include negative, zero, non-numeric) |
| `currency` | string (ISO-3) | Yes | Three-letter uppercase currency code (`IDR`) |
| `status` | enum | Yes | `successful`, `pending`, `failed`, `reversed` |
| `merchant_id` | string | Yes | Synthetic merchant identifier (`MER-001` .. `MER-035`) |

---

## 5. `reviewed_outcomes.csv`

- **Primary key**: `review_id`
- **Clean target count**: 40 (`42` raw rows: 40 valid post-period + 2 invalid)
- **Date range**: `2026-11-02` – `2026-11-20` UTC (strictly **after** the Sep–Oct 2026 event period)

| Column | Type | Required | Description |
| --- | --- | :---: | --- |
| `review_id` | string | Yes | Unique human review identifier (`REV-NNN`) |
| `customer_id` | string (FK) | Yes | Reviewed customer |
| `outcome` | enum | Yes | `confirmed_fraud`, `confirmed_legitimate`, or `inconclusive` |
| `reviewed_at` | UTC timestamp | Yes | Post-period review timestamp (must be `> 2026-10-31T23:59:59Z`) |
| `reviewer_id` | string | Yes | Synthetic reviewer ID (`ANALYST-001` .. `ANALYST-003`) |
| `review_notes` | string | No | Synthetic review summary text |
