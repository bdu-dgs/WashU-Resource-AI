from fastapi import FastAPI
from fastapi.responses import JSONResponse
from app.schemas import ChatRequest, SearchResponse, ChatResponse
from app.crud import search_all_resources
from app.db import get_connection
from app.ai import AIServiceUnavailable, generate_chat_response
from fastapi.middleware.cors import CORSMiddleware
from openai import APIError
import psycopg2
from contextlib import closing

app = FastAPI()


@app.exception_handler(psycopg2.Error)
def database_error(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


@app.exception_handler(APIError)
def ai_error(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "AI service unavailable"})


@app.exception_handler(AIServiceUnavailable)
def ai_configuration_error(_request, _error):
    return JSONResponse(status_code=503, content={"detail": "AI service unavailable"})

origins = [
    "http://localhost:3000",
    "http://localhost:5173",
    "https://washu-plan-builder.vercel.app"
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

@app.get("/debug-openapi")
def debug_openapi():
    return {
        "app_type": str(type(app)),
        "openapi_url": app.openapi_url,
        "docs_url": app.docs_url,
        "redoc_url": app.redoc_url,
    }

@app.get("/test")
def test():
    return {"ok": True}

@app.get("/")
def root():
    return {"message": "Backend is running"}


@app.get("/test-db")
def test_db():
    with closing(get_connection()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1;")
            result = cur.fetchone()
    return {"result": result}


@app.post("/search", response_model=SearchResponse)
def search(request: ChatRequest):
    results = search_all_resources(request.question)
    return {"results": results}


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest):
    resources = search_all_resources(request.question)

    answer = generate_chat_response(
        year=request.year,
        major=request.major,
        question=request.question,
        resources=resources,
        history=request.history
    )

    cleaned_resources = []
    for r in resources:
        cleaned_resources.append({
            "name": r["name"],
            "type": r["type"],
            "description": r["description"],
            "url": r["url"],
            "why_matched": r["why_matched"]
        })

    return {
        "answer": answer,
        "resources": cleaned_resources
    }
