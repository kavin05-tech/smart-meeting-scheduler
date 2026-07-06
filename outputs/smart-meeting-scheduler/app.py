from pathlib import Path

from flask import Flask

from models import db, seed_sample_data
from routes import bp


def create_app():
    base_dir = Path(__file__).resolve().parent
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "change-this-secret-key"
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{(base_dir / 'database.db').as_posix()}"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    db.init_app(app)
    app.register_blueprint(bp)

    with app.app_context():
        db.create_all()
        seed_sample_data()

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
