# Expose the Flask app to the server process (Waitress/IIS)
from enrollment_flask import app

if __name__ == "__main__":
    app.run()
