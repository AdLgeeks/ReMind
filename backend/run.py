import uvicorn

if __name__ == "__main__":
    print("Starting Personal Memory OS server on http://0.0.0.0:8080 ...")
    uvicorn.run("main:app", host="0.0.0.0", port=8080, reload=True)
