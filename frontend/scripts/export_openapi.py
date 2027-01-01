"""Write the backend's OpenAPI document to a file, without a database, Redis or network.

Run with the backend environment:  backend/.venv/Scripts/python frontend/scripts/export_openapi.py OUT
The settings below are placeholders: nothing connects to them. Only the document is built.
"""

import json
import sys

from cmam_dhrs.core.config import Settings
from cmam_dhrs.main import create_app

settings = Settings(
    database_url="postgresql+asyncpg://x:y@127.0.0.1:1/openapi_export",
    redis_url="redis://127.0.0.1:1/0",
    secret_key="openapi-export-only",
    app_env="development",
    _env_file=None,
)
document = create_app(settings).openapi()
with open(sys.argv[1], "w", encoding="utf-8", newline="\n") as handle:
    json.dump(document, handle, indent=2, ensure_ascii=False)
    handle.write("\n")
print(f"{len(document['paths'])} paths")
