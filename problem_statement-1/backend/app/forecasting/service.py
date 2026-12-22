from typing import Any, Dict, List
from sqlalchemy.orm import Session

from app.db.models import ForecastResult


class ForecastingService:
    """Forecasting service interface.

    No unvalidated ML model is executed here. Real model training and inference
    will be plugged in once validated against challenge data.
    """

    @staticmethod
    def bulk_insert_forecasts(db: Session, records: List[Dict[str, Any]]) -> int:
        if not records:
            return 0
        db.bulk_insert_mappings(ForecastResult, records)
        db.commit()
        return len(records)
