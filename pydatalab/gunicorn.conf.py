# This file was edited with the assistance of an AI model and requires human review from the contributor.
# Gunicorn loads this file automatically when started from this directory (as in
# the Docker image, where it is `/app/gunicorn.conf.py`). Command-line options and
# `GUNICORN_CMD_ARGS` still apply on top of it.

# Route gunicorn's own log lines through datalab's handler, so that they are
# also written as JSON when `PYDATALAB_LOG_FORMAT=json` (no change otherwise)
logger_class = "pydatalab.gunicorn_logging.GunicornLogger"
