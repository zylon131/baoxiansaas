"""Create independent local secrets without printing them."""

import secrets
from pathlib import Path

from cryptography.fernet import Fernet


def main():
    admin, migrate, runtime = (secrets.token_urlsafe(32) for _ in range(3))
    with Path(".env").open("x", encoding="ascii", newline="\n") as file:
        file.write(f"POSTGRES_PASSWORD={admin}\nMIGRATION_PASSWORD={migrate}\nRUNTIME_PASSWORD={runtime}\n")
        file.write(f"MIGRATION_DATABASE_URL=postgresql+psycopg://investigation_migrate:{migrate}@database/investigation\n")
        file.write(f"DATABASE_URL=postgresql+psycopg://investigation_runtime:{runtime}@database/investigation\n")
        file.write(f"AUTH_ENCRYPTION_KEY={Fernet.generate_key().decode()}\nAPP_ORIGIN=https://localhost:8443\n")
    Path(".local/tls").mkdir(parents=True, exist_ok=True)
    print("Local configuration created.")


if __name__ == "__main__":
    main()
