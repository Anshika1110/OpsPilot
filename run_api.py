"""Start the local API, reading optional project configuration from .env."""
from pathlib import Path
from dotenv import load_dotenv
import uvicorn

if __name__ == "__main__":
    load_dotenv(Path(__file__).resolve().with_name(".env"), override=False)
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000)
