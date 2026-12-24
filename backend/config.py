import os
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"

load_dotenv(ENV_FILE)


def get_required_env(name):
    value = os.getenv(name)

    if not value:
        raise RuntimeError(
            f"Missing required environment variable: {name}"
        )

    return value


def get_db_config():
    return {
        "host": get_required_env("DB_HOST"),
        "user": get_required_env("DB_USER"),
        "password": get_required_env("DB_PASSWORD"),
        "database": get_required_env("DB_NAME"),
    }


def get_db_connection():
    return mysql.connector.connect(**get_db_config())


def get_email_config():
    return {
        "sender": get_required_env("EMAIL_SENDER"),
        "receiver": get_required_env("EMAIL_RECEIVER"),
        "password": get_required_env("EMAIL_APP_PASSWORD"),
    }