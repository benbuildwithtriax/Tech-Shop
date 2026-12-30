import sqlite3

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.engine import Engine
from flask_jwt_extended import JWTManager
from flask_marshmallow import Marshmallow
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate


# Instantiated here, not in __init__.py — this is what lets models.py
# and routes.py both import `db` without importing the app itself,
# which is what causes circular imports.
db = SQLAlchemy()
jwt = JWTManager()
ma = Marshmallow()
cors = CORS()
limiter = Limiter(key_func=get_remote_address)
migrate = Migrate()


# ------------------------------------------------------------
# SQLite foreign-key enforcement
#
# SQLite ships with foreign keys OFF: every ForeignKey() in the models
# is decorative until each new connection runs this PRAGMA. Without it,
# deleting an item silently left wishlist/review/purchase rows pointing
# at an id that no longer existed. With it, the database itself refuses
# to create a dangling reference.
#
# Listening on the Engine class (not one engine instance) covers every
# engine the app creates: the dev DB, each test's temp DB, and the one
# Flask-Migrate uses. The isinstance check makes it a no-op on
# PostgreSQL/MySQL, which enforce foreign keys by default.
# ------------------------------------------------------------
@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()