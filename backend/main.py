"""Compatibility entry point; the application lives in src/cmam_dhrs."""

import uvicorn

if __name__ == "__main__":
    uvicorn.run("cmam_dhrs.main:create_app", factory=True, host="127.0.0.1", port=8001)
