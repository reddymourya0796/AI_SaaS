from routes.auth import router as auth_router
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from routes.health import router as health_router
from routes.version import router as version_router
from routes.auth import router as auth_router
from routes.tenants import router as tenant_router


app = FastAPI(
    title="FastAPI Application",
    description="Backend API Application",
    version="1.0.0"
)


# CORS Configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # Change to frontend URL in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Global Exception Handler
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    print(exc)   # Temporary for debugging

    return JSONResponse(
        status_code=500,
        content={
            "status": "error",
            "message": str(exc)
        }
    )


# Health Check API
@app.get("/health")
async def health_check():
    return {
        "status": "success",
        "message": "Application is running"
    }


# Version API
@app.get("/version")
async def version_check():
    return {
        "application": "FastAPI Application",
        "version": "1.0.0"
    }


# Register Routes
app.include_router(health_router)
app.include_router(version_router)
app.include_router(auth_router)
app.include_router(tenant_router)


# Startup Event
@app.on_event("startup")
async def startup_event():
    print("FastAPI application started successfully")


# Root API
@app.get("/")
async def root():
    return {
        "message": "Welcome to FastAPI Application"
    }
    
    