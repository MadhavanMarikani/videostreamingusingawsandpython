# Setup Guide

## Local Development (Mock AWS Mode)

1. Create a virtual environment (recommended) and install backend dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env`:
   - `AWS_MOCK_MODE=true` uses local disk storage (`.local_s3_mock/`) and SQLite (`aws_video_stream.db`) so you can test the full upload -> HLS -> WebVTT -> playback flow without AWS credentials.
3. Start the FastAPI server:
   ```bash
   uvicorn app.main:app --reload --port 8000
   ```
4. Start the React frontend:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
5. Open `http://localhost:5173`.

## Switching to MySQL

Set `DATABASE_URL` in `.env`:
```env
DATABASE_URL=mysql+pymysql://admin:password@localhost:3306/aws_video_stream
```
Apply the DDL in `app/database/migrations/mysql_schema.py` or let SQLAlchemy initialize tables on startup.
