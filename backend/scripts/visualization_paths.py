"""Keep checked-out datasets and generated experiments inside this repository."""
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
GARMENT_ROOT = REPO_ROOT / 'garment'
EXPERIMENT_ROOT = REPO_ROOT / 'outfit_visualization_test'
