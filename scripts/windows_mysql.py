"""Provision only new Yugma databases on the local Windows MySQL service."""

import os
import re
import subprocess
from pathlib import Path

from data.scripts.provision import statements

BASE = Path(os.environ["PROGRAMFILES"])
MYSQL = BASE / "MySQL/MySQL Server 8.0/bin/mysql.exe"


def execute(sql):
    result = subprocess.run(
        [
            MYSQL,
            "--login-path=yugma-admin",
            "--host=127.0.0.1",
            "--port=3306",
            "--ssl-mode=REQUIRED",
            "--batch",
            "--skip-column-names",
        ],
        input=sql,
        check=False,
        text=True,
        capture_output=True,
    )
    if result.returncode:
        code = re.search(r"ERROR [0-9]+", result.stderr)
        raise SystemExit(
            "MySQL provisioning failed. Check yugma-admin and local grants. " + (code[0] if code else "")
        )
    return result.stdout.strip()


def main():
    if (
        execute("""SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name IN
                  ('yugma_accounts','yugma_clean','yugma_corrupt');
                  SELECT COUNT(*) FROM mysql.user WHERE user IN ('yugma_app','yugma_readonly','yugma_loader');""").split()
        != ["0", "0"]
    ):
        raise SystemExit("Yugma schemas or service accounts already exist. No changes made.")
    # The installer generates a private CA. Save only its public certificate from the local service.
    chain = subprocess.run(
        [
            BASE / "Git/usr/bin/openssl.exe",
            "s_client",
            "-connect",
            "127.0.0.1:3306",
            "-starttls",
            "mysql",
            "-showcerts",
        ],
        input="",
        check=True,
        text=True,
        capture_output=True,
        timeout=12,
    )
    certs = re.findall(
        r"-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----", chain.stdout
    )
    if len(certs) != 2:
        raise SystemExit("Expected the default MySQL server and CA certificates.")
    execute(";\n".join(statements(local=True)) + ";")
    (Path(os.environ["LOCALAPPDATA"]) / "Yugma" / "mysql-ca.pem").write_text(
        certs[-1] + "\n", encoding="ascii"
    )
    print("Dedicated Windows MySQL databases and local-only roles created.")


if __name__ == "__main__":
    main()
