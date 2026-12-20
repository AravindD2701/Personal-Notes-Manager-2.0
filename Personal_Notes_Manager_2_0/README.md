# Personal Notes Manager 2.0

A Flask + SQLite notes application with registration, login, individual user notes, CRUD, search, categories, pinned notes, profile editing, password changes, and dark mode.

## Run on Windows

1. Open this folder in VS Code.
2. Create/activate a virtual environment:

   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate
   ```

3. Install requirements:

   ```powershell
   pip install -r requirements.txt
   ```

4. Start the application:

   ```powershell
   python app.py
   ```

5. Open http://127.0.0.1:5000/register

## Existing database

Keep your existing `notes.db` file in the project root. On startup, the app creates missing tables/columns without dropping the old notes table. If an older database has unassigned notes, they are assigned to the first registered account.

## Important

This is a learning/demo application. Before public deployment, set a strong random `SECRET_KEY` environment variable, disable Flask debug mode, use HTTPS, and review deployment security.
