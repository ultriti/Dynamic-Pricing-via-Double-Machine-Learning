from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

UPLOAD_DIR = DATA_DIR / "uploads"
MODEL_PATH = BASE_DIR / "models" / "conversion_causal_forest_v1.joblib"
MODEL_VERSIONS_DIR = BASE_DIR / "models" / "versions"
ALLOCATION_DIR = DATA_DIR / "allocations"
RAW_HILLSTROM_PATH = (
    DATA_DIR
    / "raw"
    / "Kevin_Hillstrom_MineThatData_E-MailAnalytics_DataMiningChallenge_2008.03.20.csv"
)

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
