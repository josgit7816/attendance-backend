from flask import Flask, jsonify
from flask.json.provider import DefaultJSONProvider
from datetime import datetime, timezone, timedelta
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_jwt_extended import JWTManager
from .config import Config


""" class LocalTimeJSONProvider(DefaultJSONProvider):
    def default(self, obj):
        # Automatically convert datetimes to local time (UTC-5)
        if isinstance(obj, datetime):
            panama_tz = timezone(timedelta(hours=-5))
            return obj.astimezone(panama_tz).isoformat()
        return super().default(obj)
     """
db = SQLAlchemy()
migrate = Migrate()
jwt = JWTManager()

def create_app():
    app = Flask(__name__)

    """   app.json_provider_class = LocalTimeJSONProvider
    app.json = app.json_provider_class(app) """
    
    CORS(app)
    app.config.from_object(Config)

    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)

    from .routes import api_bp
    app.register_blueprint(api_bp, url_prefix='/api/v1')

    return app