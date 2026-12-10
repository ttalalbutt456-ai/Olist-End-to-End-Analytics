# Environment audit (Phase 0)

Audit performed at project start (2026-12-06/07) on the student's Windows 11 Pro workstation.  Every line below was
checked with a command; nothing is assumed.

| Item | Finding | Impact |
|---|---|---|
| Working folder | Contained only `Assignment-3-4-IDS-06102026-083345am.docx` (+ Word lock file). No prior project work to preserve. | Project created in sub-folder `Olist-End-to-End-Analytics/`. |
| Assignment spec | Read in full from the .docx (core track table, 6 specialization tracks, deliverables, slide flow, grading, timeline W1-W8 ending 10 Dec). | Drives `requirements_matrix.csv`. |
| Python | 3.14.0 (default), 3.11 (64-bit), 3.13 (Store). | Project venv on **Python 3.11** (best wheel coverage for GX, MLflow, SHAP, LightGBM, PyTorch). |
| System Python libs | pandas 3.0.1 / numpy 2.4.2 present but **Great Expectations, MLflow, SHAP, LightGBM, PyTorch, pyarrow, deltalake missing**; GX 1.3.5 requires pandas < 2.2. | Isolated `.venv` with pinned versions (`requirements.txt`); first resolve failed on pandas pin and was fixed (pandas 2.1.4). |
| Network | Downloads measured at ~19-160 kB/s (Kaggle 44.7 MB archive took ~5 min; pyarrow 25 MB took 8 min 50 s). | Long dependency installs; work was parallelised around them. |
| Dataset | Not present locally. Downloaded anonymously from the official Kaggle endpoint `kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce` (HTTP 200, 44,717,580 bytes, zip integrity test passed, 9 CSVs). | No Kaggle credentials needed. |
| Power BI Desktop | Microsoft Store edition **2.160.1151.0** installed (ships base theme Fluent2-CY26SU11, PBIP/TMDL/PBIR support). | PBIP project (TMDL model + PBIR report) generated as text and opened in Desktop. |
| DAX Studio | **Not installed.** | Needed for Stage 6 evidence - see blockers. |
| Tabular Editor (2 or 3) | **Not installed.** | Needed for BPA - see blockers. |
| Microsoft Fabric | `az account show` -> not logged in. No Fabric workspace/capacity information available. | **Blocker**: needs the student's work/school Microsoft account + Fabric (trial) capacity. |
| .NET | SDK 9.0.311; runtimes 6/8/9. | Used for a small TOM/ADOMD measurement tool against Power BI Desktop's local engine. |
| Microsoft Office | Word, PowerPoint, Excel installed. | Memo/appendix rendered to PDF to verify page limits; deck rendered for visual QA. |
| Git / GitHub CLI | git and gh installed; folder is not a git repo. | Repo initialised locally; pushing to GitHub needs the student's approval/account. |
| Java / Spark | Not installed. | Fabric notebooks are PySpark; local pipeline uses pandas + delta-rs (same Delta format as OneLake). |
| Disk space (found during Stage 5) | **C: had ~0.2 GB free** (277 GB drive, 100% used); D: ~82 GB free. The PyTorch install failed with `No space left on device`. | Obsolete Delta file versions removed with `VACUUM` (34 files: Bronze 210->70 MB, Silver 102->51 MB, Gold 75->51 MB); PyTorch installed on D: and linked with a `.pth` file (see `reproducibility.md`). The student's own files and the pip cache were **not** touched. Power BI Desktop also needs free space on C: for its local engine - freeing space is a student action. |

## External blockers (require the student)

*Update 2026-12-09/10: all three were resolved later. The student approved the downloads of DAX Studio 3.6.2 and
Tabular Editor 2.29.0 and signed in to a Fabric trial (`az login`); the agent then captured the Power BI tool evidence
and deployed and ran the solution in Fabric (`optimization_report.md`, `fabric_deployment.md`). This audit is kept as
it was at the start of the project.*
1. **Fabric access** - a Microsoft Entra (work/school) account with a Fabric capacity or free Fabric trial, then `az login`.
   Personal Microsoft accounts (e.g. @gmail.com sign-ins) cannot use Fabric.
2. **DAX Studio and Tabular Editor 2** - free tools; installation needs the student's approval (downloads from the
   official GitHub releases).
3. **Screenshots inside Power BI Desktop / DAX Studio / Tabular Editor** - must be captured from the student's own model.
