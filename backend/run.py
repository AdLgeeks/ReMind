import os
import uvicorn

if __name__ == "__main__":
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8080"))
    print(f"Starting Personal Memory OS server on http://{host}:{port} ...")
    uvicorn.run("main:app", host=host, port=port, reload=True)
