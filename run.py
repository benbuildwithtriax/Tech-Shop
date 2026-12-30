import os

from app import create_app
from app.services.background import start_background_jobs

app = create_app()

if __name__ == "__main__":
    # The debug reloader runs this file twice: a watcher process that
    # only restarts the server, and the child that actually serves
    # requests (WERKZEUG_RUN_MAIN=true). Start the timer in the serving
    # process only, so there's exactly one per running API.
    if not app.config["DEBUG"] or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        start_background_jobs(app)

    # Debug comes from FLASK_DEBUG via Config.DEBUG, which
    # validate_config() has already refused in production.
    app.run(debug=app.config["DEBUG"])
