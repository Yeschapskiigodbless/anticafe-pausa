import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app import create_app
from app.extensions import db
from app.models import Resource, Tariff
from app.routes import SEED_RESOURCES, SEED_TARIFFS


app = create_app()

with app.app_context():
    db.create_all()

    for item in SEED_RESOURCES:
        existing = db.session.query(Resource).filter_by(code=item["code"]).one_or_none()
        if existing is None:
            db.session.add(Resource(**item))
        else:
            for key, value in item.items():
                setattr(existing, key, value)

    for item in SEED_TARIFFS:
        existing = db.session.query(Tariff).filter_by(code=item["code"]).one_or_none()
        if existing is None:
            db.session.add(Tariff(**item))
        else:
            for key, value in item.items():
                setattr(existing, key, value)

    db.session.commit()
    print("База данных инициализирована. Добавлены ресурсы и тарифы.")
