# FastAPI Project

A production-ready asynchronous Python backend service built with FastAPI, SQLAlchemy, and PostgreSQL.

## Tech Stack

- **Framework**: FastAPI (0.110.0)
- **ASGI Server**: Uvicorn
- **Data Validation & Settings**: Pydantic v2 & Pydantic Settings
- **ORM & Migrations**: SQLAlchemy 2.0 & Alembic
- **Database**: PostgreSQL (via psycopg2-binary)
- **Testing**: Pytest & HTTPX

## Project Structure

```text
├── alembic/              # Database migrations
├── app/                  # Main application package
│   ├── api/              # API routers and endpoints
│   ├── core/             # Configuration, security, and database setup
│   ├── models/           # SQLAlchemy models
│   ├── schemas/          # Pydantic validation schemas
│   └── services/         # Business logic
├── tests/                # Automated test suite
├── .env                  # Environment variables (local)
├── requirements.txt      # Project dependencies
└── README.md             # Project documentation
```

## Getting Started

### Prerequisites

- Python 3.10+
- PostgreSQL

### Installation

1. Clone the repository and navigate to the project root.

2. Create and activate a virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. Configure environment variables:
   Create a `.env` file in the root directory based on your environment:
   ```env
   DATABASE_URL=postgresql://user:password@localhost:5432/dbname
   ```

### Running the Application

Start the development server with auto-reload enabled:
```bash
uvicorn app.main:app --reload
```

The API documentation will be available at:
- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc

### Running Tests

Execute the test suite using pytest:
```bash
pytest
```