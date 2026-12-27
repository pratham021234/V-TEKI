# UI Screenshots Directory

Automated browser screenshot capture could not succeed in this Windows environment:
1. **Google Chrome remote debugging:** `DevToolsActivePort` missing at `C:\Users\sh\AppData\Local\Google\Chrome\User Data\DevToolsActivePort`.
2. **Playwright / Selenium:** Not installed in `.venv`.
3. **Microsoft Edge headless (`msedge.exe --headless=new`):** Failed with `LoadEnclaveImageW failed, error code 577` and `Failed to claim pipe name plugin_browser_pipe_Default_; another process may already own it: Access is denied. (0x5)`.

**No screenshots were fabricated.** Status of visual PNG screenshots (`RR-29`) remains **`PARTIAL`**.

All **9/9** Streamlit screens were verified error-free against the live FastAPI backend via Streamlit `AppTest` (`exceptions=0, errors=0` on every screen).

To capture genuine PNG screenshots locally while both servers are running (`http://127.0.0.1:8501`):
1. `01_executive_overview.png`
2. `02_risk_analytics.png`
3. `03_investigation_queue.png`
4. `04_customer_investigation_CUST-1001.png`
5. `05_model_comparison.png`
6. `06_data_quality_quarantine.png`
7. `07_case_management_timeline.png`
8. `08_methodology_responsible_use.png`
9. `09_audit_viewer.png`
