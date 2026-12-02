
# Autonomy Map API

A containerized Python backend for vehicle observations
and graph-based routing.

## Features
- REST API built with FastAPI
- Pydantic request validation
- Breadth-first search (BFS) route finding
- PostgreSQL/PostGIS spatial data storage
- Persistent vehicle observations
- Parameterized SQL queries
- Docker Compose multi-service deployment
- Automated unit and integration tests

## Tech Stack
Python, FastAPI, PostgreSQL, PostGIS, Psycopg,
Docker, Docker Compose, Pytest

## Quick Start
1. Create a `.env` file containing:
   POSTGRES_PASSWORD=<your-local-development-password>

2. Start the services:
   docker compose up --build -d

3. Open:
   http://localhost:8000/docs

4. Run tests:
   docker compose exec api python -m pytest -v

Note: The application expects an initialized PostgreSQL
database containing the vehicle_observations table.
Database migrations are not yet included.
