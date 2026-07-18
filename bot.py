import logging

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
)

import config
import db

from handlers.admin import register_admin_handlers
from handlers.customer import register_customer_handlers
from handlers.orders import register_order_handlers
from handlers.products import register_product_handlers

from services.scheduler import start_scheduler


logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)


def build_application():

    app = (
        ApplicationBuilder()
        .token(config.BOT_TOKEN)
        .build()
    )

    register_admin_handlers(app)
    register_customer_handlers(app)
    register_order_handlers(app)
    register_product_handlers(app)

    start_scheduler(app)

    return app


def main():

    if not config.BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is missing.")

    logger.info("Initializing database...")

    db.init_db()

    logger.info("Building application...")

    app = build_application()

    logger.info("Bot started.")

    app.run_polling(
        allowed_updates=Update.ALL_TYPES,
    )


if __name__ == "__main__":
    main()