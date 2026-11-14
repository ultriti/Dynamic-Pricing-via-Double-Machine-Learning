# Backend

## Run locally

From this directory, install the dependencies and start the API:

```powershell
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload
```

The API and interactive docs are available at `http://localhost:8000` and
`http://localhost:8000/docs`. All application endpoints are under `/api/v1`.
The frontend API client uses this versioned prefix.

## Layout

- `main.py` creates the FastAPI application, configures middleware, and mounts the v1 router.
- `api/v1/routes.py` mounts the versioned router; `api/v1/controllers/` groups endpoint controllers by feature.
- `api/v1/schemas/` contains request and response models.
- `config/` contains shared paths, settings, and dataset constants.
- `services/` contains dataset/model workflows and causal, allocation, pricing, and archive logic.
- `dependencies/` is reserved for FastAPI dependency providers; feature workflows belong in `services/`.
- `utils/` contains shared utility functions.
- `tests/` contains backend tests.
- `data/` and `models/` contain local datasets, generated reports, and model artifacts.
- `draft/` keeps tracked experiments and duplicate/unused modules out of the active runtime path.

Run the backend tests from the repository root with:

```powershell
python -m pytest backend\tests -q
```
