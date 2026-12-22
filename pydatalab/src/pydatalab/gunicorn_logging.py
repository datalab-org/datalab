# This file was edited with the assistance of an AI model and requires human review from the contributor.
"""A gunicorn logger class that, when `LOG_FORMAT="json"`, writes gunicorn's own
error log (e.g., boot messages and worker timeouts) through datalab's console
handler, so that it comes out in the same JSON format as the app's logs.

It is enabled by the `gunicorn.conf.py` shipped next to `pyproject.toml`, which
gunicorn loads automatically when started from that directory (as in the Docker
image), or explicitly with `--logger-class pydatalab.gunicorn_logging.GunicornLogger`.
With the default `pretty` format, gunicorn's logging is left unchanged.
"""

import logging

from gunicorn.glogging import Logger


class GunicornLogger(Logger):
    def setup(self, cfg):
        super().setup(cfg)

        from pydatalab.config import CONFIG

        if CONFIG.LOG_FORMAT != "json":
            return

        from pydatalab import logger as datalab_logger

        console_handler = datalab_logger.CONSOLE_HANDLER
        if console_handler is None:
            return

        # Replace gunicorn's own console handler (but not any log file or
        # syslog handler that has been configured) with datalab's
        for handler in list(self.error_log.handlers):
            if (
                getattr(handler, "_gunicorn", False)
                and type(handler) is logging.StreamHandler
                and handler is not console_handler
            ):
                self.error_log.removeHandler(handler)
        if console_handler not in self.error_log.handlers:
            self.error_log.addHandler(console_handler)
