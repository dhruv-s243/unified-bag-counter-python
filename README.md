# Unified Bag Counter Project

Welcome to the **Unified Industrial Bag Counter Platform**.

The complete production codebase, documentation, models, plant configurations, and tests are located inside:

👉 **[`UNIFIED_BAG_COUNTER_PYTHON/`](file:///c:/Users/Dhruv/Desktop/final/UNIFIED_BAG_COUNTER_PYTHON/README.md)**

---

## Quick Navigation

- **Production Manual & Documentation:** [`UNIFIED_BAG_COUNTER_PYTHON/README.md`](file:///c:/Users/Dhruv/Desktop/final/UNIFIED_BAG_COUNTER_PYTHON/README.md)
- **Source Migration & Integration Audit:** [`UNIFIED_BAG_COUNTER_PYTHON/SOURCE_INTEGRATION_REPORT.md`](file:///c:/Users/Dhruv/Desktop/final/UNIFIED_BAG_COUNTER_PYTHON/SOURCE_INTEGRATION_REPORT.md)
- **Architectural Comparison (WLM vs TLM):** [`UNIFIED_BAG_COUNTER_PYTHON/WLM_VS_TLM_ARCHITECTURE_REPORT.md`](file:///c:/Users/Dhruv/Desktop/final/UNIFIED_BAG_COUNTER_PYTHON/WLM_VS_TLM_ARCHITECTURE_REPORT.md)
- **System Testing & Validation Report:** [`UNIFIED_BAG_COUNTER_PYTHON/TESTING_REPORT.md`](file:///c:/Users/Dhruv/Desktop/final/UNIFIED_BAG_COUNTER_PYTHON/TESTING_REPORT.md)

---

## Quick Run Guide (Single Command)

You can run everything with **one command** using `run_all.py` or `run_all.bat`:

```powershell
cd .\UNIFIED_BAG_COUNTER_PYTHON\
.\venv\Scripts\Activate.ps1

# Run all 19 tests verifying all files and services:
python run_all.py --test

# Or launch both WLM and TLM simultaneously:
python run_all.py --all

# Or use the interactive menu:
python run_all.py
```

Or simply run the Windows batch file:
```cmd
.\run_all.bat
```
