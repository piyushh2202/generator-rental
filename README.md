# Generator Rental Manager (Flask)

## Files
| File | What it is |
|---|---|
| `app.py` | Flask backend: login, API, double-booking check, pending money |
| `db.py` | SQLite database helpers |
| `schema.sql` | Database tables |
| `templates/base.html` | Common page layout |
| `templates/login.html` | Login page |
| `templates/index.html` | Main page (bookings, pending money, generators) |
| `static/css/style.css` | All styling (light and dark mode) |
| `static/js/app.js` | Front-end logic (talks to the Flask API) |
| `requirements.txt` | Python packages |

The database file is created automatically at `instance/rental.db`. **That file is your data.**

## Run on your own computer (Windows)
```
cd generator_flask
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
flask --app app create-user owner@yourmail.com --role admin
flask --app app create-user staff1@yourmail.com --role staff
flask --app app run
```
Open http://127.0.0.1:5000 and sign in.
(Mac/Linux: use `source venv/bin/activate` instead of `venv\Scripts\activate`.)

## Roles
- **admin (owner):** add, edit, delete bookings and generators.
- **staff:** add and edit bookings, record payments, add generators. Cannot delete.

Create more logins any time with `create-user`. Running it for an existing email resets that password.
`flask --app app list-users` shows who has a login.

## Using it from phones on the same Wi-Fi
Run `flask --app app run --host 0.0.0.0`, then open `http://<your-computer-ip>:5000` on the phone.

## Putting it on the internet
1. Host it on a Python host (for example PythonAnywhere, Render or a small VPS).
2. Start it with `gunicorn app:app` (not `flask run`).
3. Set the environment variables `PRODUCTION=1` (needs https) and a long random `SECRET_KEY`.
4. Keep the `instance/` folder on disk that is not wiped on redeploy, because it holds `rental.db`.
5. Copy `instance/rental.db` to a safe place now and then. It is a single file, so copying it is the whole backup.
