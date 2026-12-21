"""Portable workload contract demo, not a model inference service."""
import os
from fastapi import FastAPI
app=FastAPI(title="AISX Platform Workload Demo",version="1.0.0",docs_url=None,redoc_url=None)
@app.get("/health")
def health():return {"ok":True}
@app.get("/ready")
def ready():return {"ok":True}
@app.get("/analysis")
def analysis():return {"ok":os.environ.get("AISX_FAIL_ANALYSIS","false").lower()!="true"}
@app.get("/")
def root():return {"service":"aisx-workload-demo","release":os.environ.get("AISX_RELEASE","local")}
