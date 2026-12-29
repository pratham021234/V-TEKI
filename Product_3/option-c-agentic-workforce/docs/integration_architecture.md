# WorkFlowGuard — Mock Enterprise Integration Architecture (Stage 6)

> **Important Notice:** All four adapters documented here are **deterministic in-memory simulations**. WorkFlowGuard is **not** connected to any real ERP, IAM/Active Directory/Okta, HR, or procurement platform. No real funds are transferred, no accounts are provisioned, no attendance/payroll records are altered, and no purchase orders are placed.
>
> The development `X-Employee-Id` header used in API stages is likewise a synthetic assessment mechanism, **not** production authentication.

## Category-to-Adapter Mapping (`IntegrationRegistry`)

| Request category | Adapter class | `integration_name` | Simulated operation | Reference prefix |
| --- | --- | --- | --- | --- |
| `invoice` | `ErpMockAdapter` | `mock_erp_finance` | `create_payment_instruction` | `SIM-ERP` |
| `system_access` | `IamMockAdapter` | `mock_iam_access` | `provision_system_role` | `SIM-IAM` |
| `leave` | `HrMockAdapter` | `mock_hr_leave` | `register_approved_leave` | `SIM-HR` |
| `equipment` | `ProcurementMockAdapter` | `mock_procurement_assets` | `create_equipment_request` | `SIM-PROC` |

Unknown, `None`, empty, or arbitrary category strings raise `UnsupportedIntegrationCategoryError` (`UNSUPPORTED_CATEGORY`). No dynamic class loading, request-text routing, or silent fallback is permitted.

## Extraction Schema Gaps Handled Explicitly

Inspecting Stage 1–5 extraction contracts (`app/schemas/request.py` & `app/models/extraction.py`):

- **`invoice`:** `supplier_name` is optional in Stage 2 extraction. `ErpPaymentPayload` requires explicit non-empty `payee_name` and `invoice_number` alongside normalized positive `Decimal` `amount` (`IDR`) — never fabricated.
- **`system_access`:** `requested_access_level` and `justification` are optional in Stage 2 extraction. `IamProvisionPayload` requires `employee_id`, `target_system`, and `requested_access_level`; `justification` remains optional.
- **`leave`:** `leave_end_date` may be `None` in Stage 2 when only duration is stated. `HrLeavePayload` requires `employee_id`, `start_date`, `end_date` (`>= start_date`), and `duration_days > 0`.
- **`equipment`:** `quantity` and `business_justification` are optional in Stage 2 extraction. `ProcurementOrderPayload` requires `employee_id`, `equipment_description`, and `quantity >= 1`.

## Shared Contract (`BaseMockIntegration` & `IntegrationResponse`)

Every adapter returns a Pydantic v2 `IntegrationResponse`:

- `success: bool`
- `integration_name: str`
- `operation: str`
- `external_reference: str | None` (deterministic `SIM-<PREFIX>-<SHA256[:10]>`; strictly `None` on failure, required on success)
- `result: dict[str, Any]`
- `error_code: str | None` (required on failure, `None` on success)
- `error_message: str | None`
- `simulated: Literal[True] = True`
- `completed_at: datetime`

All input payloads use `ConfigDict(extra="forbid")` so spoofed flags (`approved`, `approver_id`, `role`, `decision`) are rejected. If `request_status` is provided and is anything other than `"APPROVED"`, the adapter returns `UNAUTHORIZED_REQUEST_STATE`.

## Deterministic Failure Injection

Adapters accept `SimulatedFailureMode` via constructor or `simulate(..., failure_mode=...)`:

- `NONE` — predictable simulated success on valid payloads.
- `CONNECTION_FAILURE` -> `SIMULATED_CONNECTION_FAILURE`
- `SERVICE_UNAVAILABLE` -> `SIMULATED_SERVICE_UNAVAILABLE`
- `EXTERNAL_REJECTION` -> `SIMULATED_EXTERNAL_REJECTION`

No randomness and no user-request-text control over failure injection exist.

## Security & Approval/Execution Boundary

- Adapters are **internal modules only**; no public FastAPI endpoint exposes direct adapter invocation.
- Stage 6 does **not** trigger execution automatically on approval, does **not** transition `APPROVED` requests to `EXECUTING`/`COMPLETED`, and does **not** implement retry scheduling or idempotency orchestration (deferred to Stage 7).
- Stage 7 will verify persisted database approvals (`Request.status == APPROVED` and `Approval.decision == approved`) before calling any adapter.
- Audit action constants `INTEGRATION_SIMULATION_STARTED`, `INTEGRATION_SIMULATION_SUCCEEDED`, and `INTEGRATION_SIMULATION_FAILED` clearly mark simulated operations without implying real enterprise side effects.

## Running Stage 6 Tests

```cmd
cd D:\Projects\V-TEKI\Product_3\option-c-agentic-workforce
.venv\Scripts\python.exe -m pytest tests/test_integration_contracts.py tests/test_erp_mock.py tests/test_iam_mock.py tests/test_hr_mock.py tests/test_procurement_mock.py tests/test_integration_registry.py -v
```
