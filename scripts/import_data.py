"""Run from the project root: python -m scripts.import_data (safe to re-run)."""
import json
import sys
from pathlib import Path
from sqlalchemy import func, select
from app.db import Base, SessionLocal, engine
from app.models import Dish, Restaurant

DATA = Path(__file__).resolve().parent.parent / "data"


def main():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if "--if-empty" in sys.argv and db.scalar(select(func.count()).select_from(Dish)):
            return
        for model, name in ((Restaurant, "restaurants"), (Dish, "dishes")):
            for row in json.loads((DATA / f"{name}.json").read_text(encoding="utf-8")):
                db.merge(model(**row))
            db.commit()
            print(name, db.scalar(select(func.count()).select_from(model)))


if __name__ == "__main__":
    main()
