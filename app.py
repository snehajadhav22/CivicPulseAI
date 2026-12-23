"""Flask entry point for running CivicPulse (flask --app app.py run or python app.py)."""

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=bool(app.config.get("DEBUG", False)))
