# EconoCausal
## Project Overview and Technical Documentation

| Document field | Value |
|---|---|
| Product | EconoCausal — Campaign Intelligence and Dynamic Pricing |
| Document type | Software project overview |
| Status | Local-development / proof-of-concept application |
| Version | 1.0 |
| Last reviewed | 14 November 2026 |
| Primary interface | React web application |
| API | FastAPI, versioned under `/api/v1` |

> **Scope note:** The repository currently implements a Hillstrom email-campaign causal-analysis workflow in the web interface, plus a separate dynamic-pricing optimization API. The pricing optimizer is not currently exposed as a dedicated screen in the frontend. The distinction and model assumptions are documented below.

## 1. Executive Summary

EconoCausal is a full-stack campaign analytics prototype that helps analysts explore customer campaign data, estimate heterogeneous treatment effects, assess campaign uplift, and allocate a constrained intervention budget. Its main causal demonstration compares a **Womens E-Mail** treatment group with a **No E-Mail** control group using the Hillstrom email-marketing experiment.

The application combines a React dashboard with a FastAPI backend. The backend performs dataset inspection, DoWhy causal-effect identification, EconML Double Machine Learning (DML) estimation, uplift evaluation, and SciPy mixed-integer budget allocation. It also contains API endpoints for multi-discount pricing and dataset drift checks.

The system is intended for local experimentation and decision-support analysis. Its estimates depend on dataset quality and causal assumptions; they are not a substitute for controlled experimentation, business approval, or production risk controls.

## 2. Introduction

### 2.1 Background

Campaign teams often target customers using response probability alone. This can spend incentives on customers who would convert without an offer and miss customers whose behavior may change because of the campaign. EconoCausal focuses on estimating the **incremental effect of an intervention** and using those estimates to support targeted campaign decisions.

### 2.2 Project objective

Provide a workflow to:

1. Import and inspect campaign CSV data.
2. Check whether a dataset meets the current causal workflow's schema requirements.
3. Identify the effect implied by a configured causal graph.
4. Train and evaluate a heterogeneous treatment-effect model.
5. Prioritize customers under explicit campaign budget and intervention-cost constraints.
6. Review and export allocation prescriptions.

### 2.3 Intended users

- **Marketing or campaign analyst:** prepares campaign data and reviews uplift.
- **Data scientist / causal analyst:** reviews assumptions, identification, and model evaluation.
- **Campaign planner:** sets budget and intervention costs and reviews candidate allocations.
- **Developer / operator:** runs the local API and dashboard and inspects API documentation.

## 3. Use Cases

| Use case | User goal | Application support |
|---|---|---|
| Inspect campaign data | Upload a CSV, preview rows, and review columns and missing values. | Frontend Data workspace and dataset APIs. |
| Check causal readiness | Determine whether the upload contains the required Hillstrom fields. | Dataset inspection and compatibility checks. |
| Identify a causal effect | View the estimand implied by the configured Hillstrom DAG. | DoWhy identification endpoint and Uplift analysis screen. |
| Estimate customer uplift | Train a DML model, view held-out uplift evaluation, and score customers. | EconML `CausalForestDML` training and model APIs. |
| Plan a campaign budget | Select customers while respecting budget, intervention cost, and optional group limits. | Binary SciPy MILP allocation and results/export endpoints. |
| Explore personalized discounts | Request a multi-discount allocation and customer prescriptions. | Backend pricing endpoint; no dedicated frontend page currently. |
| Check for dataset drift | Compare current data with a baseline using statistical drift measures. | Backend drift endpoints; no dedicated frontend page currently. |
| Review the retail archive analysis | Run or review a separate archive-campaign analysis. | Archive-campaign API and backend outputs. |

## 4. Functional Scope

### 4.1 Main web application

- CSV upload (maximum 20 MB) and selection of an uploaded dataset.
- Dataset preview, schema checks, and descriptive exploratory analysis.
- A fixed Hillstrom causal graph and identification workflow.
- DML model training, customer-level effect scoring, and held-out uplift evaluation.
- Budget-constrained binary allocation and prescription review/export.

### 4.2 Current causal-analysis configuration

| Item | Current configuration |
|---|---|
| Treatment | `Womens E-Mail` (`T=1`) |
| Control | `No E-Mail` (`T=0`) |
| Outcome | Binary `conversion` |
| Excluded treatment arm | `Mens E-Mail` |
| Adjustment features | `recency`, `history_segment`, `history`, `mens`, `womens`, `zip_code`, `newbie`, `channel` |
| Excluded post-treatment variable | `visit` |

The current treatment/outcome/model configuration is fixed in the backend. The role and feature selectors in the Data workspace support schema review; they do not reconfigure the causal model. Generic CSVs can be inspected, but a successful upload does not make them suitable for causal training or allocation.

### 4.3 Dynamic-pricing API scope

The backend exposes `POST /api/v1/pricing/optimize` for a three-choice discount decision (`$0`, `$10`, or `$20`) and `GET /api/v1/pricing/quadrants` for segment descriptions. The endpoint requires a compatible active causal model and dataset.

This capability is **experimental**: it reuses the current email-treatment model's effect as the `$10` discount effect, derives the `$20` effect by scaling and clipping that estimate, and calculates a baseline purchase probability from `history`. These are assumptions in the current implementation, not discount effects learned from randomized discount-level data. Treat its revenue output as a prototype estimate, not a validated financial forecast. The pricing route currently returns a summary and up to 100 sample prescriptions and does not provide a dedicated UI or full-result export workflow.

## 5. Solution Architecture

### 5.1 Component view

```mermaid
flowchart LR
    U[Analyst / campaign planner] --> FE[React dashboard]
    FE -->|HTTP / JSON| API[FastAPI v1 API]
    FE -->|CSV upload| API
    API --> DS[Dataset inspection and preparation]
    API --> DW[DoWhy identification]
    API --> ML[EconML DML training and scoring]
    API --> OPT[SciPy budget / pricing optimization]
    API --> DRIFT[Drift analysis]
    DS --> FS[(Local CSV data)]
    ML --> MODEL[(Versioned joblib model bundles)]
    OPT --> OUT[(Allocation results and metadata)]
    API -->|JSON, CSV download| FE
```

### 5.2 Repository structure

| Path | Responsibility |
|---|---|
| `frontend/src/` | React application, pages, charts, components, and HTTP client. |
| `backend/main.py` | FastAPI application setup, CORS, and API mounting. |
| `backend/api/v1/controllers/` | HTTP endpoints grouped by feature area. |
| `backend/api/v1/schemas/` | Pydantic request/response definitions. |
| `backend/services/` | Dataset, causal, model, allocation, pricing, and drift workflows. |
| `backend/config/` | Settings, paths, and shared constants. |
| `backend/data/` | Local input datasets, uploads, and generated outputs. |
| `backend/models/versions/` | Versioned serialized model bundles and metadata. |
| `backend/tests/` | Backend unit and integration-oriented tests. |

The application uses local files for datasets, models, and generated results; a relational database is not part of the current architecture.

## 6. Technology Stack

| Layer | Technology | Purpose in this project |
|---|---|---|
| Frontend framework | React 19 | Builds the dashboard and reusable interface components. |
| Frontend build tooling | Vite 8 | Provides the development server and production bundling. |
| Routing | React Router 7 | Routes users between data, uplift, allocation, preview, and EDA screens. |
| HTTP client | Axios | Calls the versioned API, adds active-dataset context, and handles uploads/downloads. |
| Charts | Plotly.js, Recharts | Renders exploratory analysis and causal evaluation visualizations. |
| UI styling | Tailwind CSS 4 and project CSS | Provides layout, components, and responsive styling. |
| Backend framework | FastAPI | Exposes the REST API and interactive OpenAPI documentation. |
| API validation | Pydantic / pydantic-settings | Validates request payloads and application settings. |
| Data handling | Pandas, NumPy | Reads, validates, transforms, and summarizes tabular datasets. |
| Causal inference | DoWhy 0.14.x | Builds the configured causal model and identifies the estimand. |
| Treatment-effect ML | EconML `CausalForestDML` | Estimates heterogeneous treatment effects using Double Machine Learning. |
| General ML / preprocessing | scikit-learn | Provides preprocessing, imputation, encoding, and supporting estimators. |
| Optimization | SciPy `milp` | Solves binary budget-allocation and multi-discount optimization problems. |
| Model persistence | joblib | Saves versioned Python model bundles and related metadata. |
| ASGI server | Uvicorn | Runs the FastAPI application locally. |
| Test framework | pytest | Runs backend tests for data, causal, model, and allocation behavior. |

### 6.1 Technology explanation

- **Double Machine Learning (DML):** separates nuisance-model estimation from treatment-effect estimation and uses cross-fitting to reduce overfitting bias under its assumptions.
- **Causal Forest:** estimates conditional treatment effects that vary across customer profiles. Individual effect estimates are modeled counterfactual differences, not directly observed customer outcomes.
- **DoWhy:** represents the configured causal assumptions as a graph and identifies an estimand when the graph and data support it. Identification does not validate the assumptions themselves.
- **Mixed-integer linear optimization:** represents customer choices as binary decisions and selects a feasible set under budget and optional customer/segment constraints.
- **Uplift / Qini evaluation:** ranks customers by estimated effect and reports held-out targeting performance relative to a random-targeting reference.

## 7. End-to-End Workflow

```mermaid
flowchart TD
    A[Start local API and frontend] --> B[Upload or select CSV]
    B --> C[Inspect preview, columns, missingness, and compatibility]
    C --> D{Hillstrom-compatible?}
    D -- No --> E[Continue descriptive exploration; causal workflow stays disabled]
    D -- Yes --> F[Identify configured effect with DoWhy]
    F --> G[Train cross-fitted EconML DML model]
    G --> H[Evaluate held-out uplift and score eligible customers]
    H --> I[Save versioned model bundle and metadata]
    I --> J[Set budget and intervention cost]
    J --> K[Run binary allocation optimization]
    K --> L[Review summary, segments, and customer prescriptions]
    L --> M[Export allocation CSV]
```

### 7.1 Workflow details

1. **Start services:** run FastAPI on port `8000` and Vite on port `5173`.
2. **Prepare data:** upload a CSV and select it as the active dataset.
3. **Inspect:** review row/column counts, sample rows, missing values, and the required schema.
4. **Identify:** request the DoWhy estimand for the configured Womens E-Mail versus No E-Mail comparison.
5. **Train and evaluate:** fit the DML model, evaluate uplift on a stratified holdout, refit for scoring, and save a versioned model.
6. **Allocate:** enter a total budget and intervention cost, with optional customer or segment bounds.
7. **Review and export:** inspect the allocation summary and customer-level reasons, filter/sort results, and download the result CSV.

### 7.2 Allocation objective

For each eligible customer \(i\), let \(\tau_i\) be the predicted treatment effect, \(c_i\) the intervention cost, and \(z_i \in \{0,1\}\) the allocation decision:

```text
maximize    sum(tau_i * z_i)
subject to  sum(c_i * z_i) <= budget
            z_i is binary
```

The current Hillstrom allocation objective is labeled **expected incremental conversions**, not profit. The application does not infer revenue for that workflow.

## 8. User Interface Screenshots

The screenshots below show the screens with customer data deselected. The allocation image shows the UI's missing-model state; it is a setup screen, not an optimization result.

### 8.1 Data workspace

Upload or select a CSV and review schema and data-quality checks.

![EconoCausal Data workspace](screenshots/01-data-workspace.png)

### 8.2 Uplift analysis

Select a compatible dataset before identifying an effect or training the DML model.

![EconoCausal Uplift analysis](screenshots/02-uplift-analysis.png)

### 8.3 Budget allocation

Allocation requires a compatible model trained for the selected dataset.

![EconoCausal Budget allocation setup](screenshots/03-budget-allocation.png)

## 9. API Overview

Interactive API documentation is available at `http://localhost:8000/docs` when the backend is running.

| Capability | Representative endpoint | Description |
|---|---|---|
| Health | `GET /api/v1/health` | Reports API health. |
| Dataset upload and inspection | `POST /api/v1/dataset/upload`, `GET /api/v1/dataset/inspect` | Stores CSV uploads and returns schema, preview, and compatibility details. |
| Exploratory analysis | `/api/v1/dataset/summary`, `/columns`, `/distribution/{column}`, `/correlation` | Returns descriptive summaries and chart-ready data. |
| Causal graph and identification | `GET /api/v1/causal/dag`, `GET /api/v1/causal/identify` | Returns the configured graph and identified estimand. |
| Model training and scoring | `POST /api/v1/causal/train`, `/api/v1/model/ite`, `/api/v1/model/uplift-data` | Trains and evaluates the model or scores a compatible dataset. |
| Binary allocation | `POST /api/v1/allocation/optimize` | Solves and persists a budget-constrained customer allocation. |
| Allocation results | `GET /api/v1/allocation/{allocation_id}`, `/export` | Retrieves paginated results or downloads the full CSV. |
| Dynamic pricing | `POST /api/v1/pricing/optimize`, `GET /api/v1/pricing/quadrants` | Experimental API-only multi-discount recommendation. |
| Drift analysis | `GET /api/v1/drift/check`, `POST /api/v1/drift/detect` | Compares current and baseline data for drift. |
| Archive campaign | `/api/v1/archive-campaign/*` | Runs and reviews the separate local retail archive workflow. |

## 10. Data, Models, and Persistence

- Uploads are CSV files stored under `backend/data/uploads/`; the configured upload limit is 20 MB.
- The Hillstrom analysis requires the configured treatment, outcome, and feature fields. Other datasets remain available for generic preview and exploration.
- Each successful training run saves a versioned `.joblib` model bundle and JSON metadata sidecar under `backend/models/versions/`.
- Inference and allocation verify that the active model's dataset ID, feature order/types, treatment, and outcome match the selected dataset.
- Allocation CSV files and JSON metadata are stored under `backend/data/allocations/`.
- Model artifacts use Python pickle serialization through joblib. Only load model files created by a trusted local run.

## 11. Local Setup

### 11.1 Backend

From the repository root in PowerShell:

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload
```

Backend: `http://localhost:8000`  
Interactive API docs: `http://localhost:8000/docs`

### 11.2 Frontend

In a second PowerShell terminal:

```powershell
Set-Location frontend
npm install
npm run dev
```

Frontend: `http://localhost:5173`

### 11.3 Verification commands

From the repository root:

```powershell
python -m pytest backend\tests -q
```

From `frontend\`:

```powershell
npm run lint
npm run build
```

## 12. Assumptions, Constraints, and Limitations

1. **Causal assumptions:** the displayed estimand is conditional on the configured DAG and its assumptions; a result does not prove that the graph is correct.
2. **Fixed experiment contrast:** the active DML workflow estimates Womens E-Mail versus No E-Mail. It is not a general treatment/outcome configurator.
3. **Randomization-specific evaluation:** the held-out uplift calculation uses the experiment's empirical treatment share. Do not apply it unchanged to observational data with heterogeneous treatment assignment.
4. **Effect interpretation:** customer ITEs are estimated conditional effects and not observed individual counterfactuals.
5. **Pricing evidence gap:** the current discount optimizer extrapolates from an email-treatment effect and uses an assumed baseline conversion probability. It requires discount-level experimental data and validation before operational pricing decisions.
6. **No dedicated pricing/drift screens:** those capabilities are API-side in the current repository.
7. **Synchronous model training:** model training is executed within request handling and may occupy an API worker for the duration.
8. **Local-only data and models:** the application uses local filesystem storage and does not provide multi-user data isolation.
9. **No authentication:** the local-development application has no authentication or authorization and should not be exposed to untrusted networks.
10. **Financial metrics:** the Hillstrom budget-allocation result represents expected incremental conversions. It does not report profit without reliable revenue and cost inputs.

## 13. Production Readiness Considerations

Before deploying beyond a trusted local environment, the project should be reviewed for authentication and authorization, user/tenant data isolation, encrypted storage and transport, retention/deletion policies, upload and API hardening, model-artifact provenance, asynchronous job handling, observability, and reproducible model/data versioning. These are deployment considerations, not features claimed as implemented.

## 14. Glossary

| Term | Definition |
|---|---|
| ATE | Average Treatment Effect across the target population. |
| CATE / ITE | Conditional / individual-level modeled treatment-effect estimate. |
| DML | Double Machine Learning, used here to estimate heterogeneous treatment effects with cross-fitting. |
| Uplift | Incremental change in outcome attributable to treatment, as estimated by the model. |
| Qini | A measure/curve used to evaluate the effectiveness of targeting by estimated uplift. |
| MILP | Mixed-Integer Linear Programming; used for discrete allocation choices under constraints. |
| Hillstrom | Email-marketing experimental dataset used for the current causal demonstration. |
