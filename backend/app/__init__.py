from flask import Flask
from flask_cors import CORS

from .config import Config
from .routes.api import api_bp
from .services.version_store import VersionStore
from .services.document_store import DocumentStore
from .services.pdf_service import PdfService


def create_app() -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)

    CORS(app, resources={r"/api/*": {"origins": "*"}})

    store = DocumentStore(app.config["UPLOAD_ROOT"])
    pdf_service = PdfService(app.config["OUTPUT_ROOT"])
    version_store = VersionStore(app.config["DATABASE_PATH"])

    app.extensions["document_store"] = store
    app.extensions["pdf_service"] = pdf_service
    app.extensions["version_store"] = version_store

    app.register_blueprint(api_bp, url_prefix="/api")
    return app
