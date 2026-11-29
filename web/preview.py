"""
Frontend preview server (development only).

Renders the pages in web/templates so they can be viewed without the real
backend or a database. It contains no business logic: every page gets its data
from the JavaScript mock layer (static/js/core/api.js).

Run from the project root:
    pip install flask
    python web/preview.py
Then open http://127.0.0.1:5001/login in a browser.
(Opening the .html files directly from disk won't work: the {% %} / {{ }}
template tags only render when Flask serves the page.)

The real application is api/app.py (Samuel). This file is not deployed.
"""
from pathlib import Path

from flask import Flask, render_template

# Project root / web, so this works wherever this script sits (it lives in web/).
WEB_DIR = Path(__file__).resolve().parent.parent / "web"

app = Flask(
    __name__,
    template_folder=str(WEB_DIR / "templates"),
    static_folder=str(WEB_DIR / "static"),
)

# (URL path, endpoint name, template file)
# Templates link to pages with url_for("<endpoint name>"), so these endpoint
# names are the contract with the real backend: api/app.py must use the same ones.
PAGES = [
    ("/login", "login", "login.html"),
    ("/", "dashboard", "dashboard.html"),
    ("/products", "products", "products.html"),
    ("/inventory", "inventory", "inventory.html"),
    ("/users", "users", "users.html"),
    ("/reports", "reports", "reports.html"),
    ("/telegram", "telegram", "telegram.html"),
]

NOT_BUILT_YET = """<!doctype html><meta charset="utf-8"><title>Not built yet</title>
<body style="font-family:system-ui;padding:2rem">
<p><strong>{template}</strong> has not been built yet.</p>
<p><a href="/login">Back to login</a></p></body>"""


def make_view(template):
    def view():
        if not (WEB_DIR / "templates" / template).exists():
            return NOT_BUILT_YET.format(template=template), 404
        return render_template(template)
    return view


for path, endpoint, template in PAGES:
    # POST on /login only matters if JavaScript is off; the page just re-renders.
    methods = ["GET", "POST"] if endpoint == "login" else ["GET"]
    app.add_url_rule(path, endpoint, make_view(template), methods=methods)


if __name__ == "__main__":
    # Port 5001 so it doesn't clash with the real backend on 5000.
    app.run(debug=True, port=5001)
