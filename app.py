import hmac
import io
import logging
import os
import re
import secrets
from functools import wraps
from pathlib import Path

import pg8000.dbapi as pg
from flask import Flask, abort, flash, jsonify, redirect, render_template, request, send_file, session, url_for
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from werkzeug.security import check_password_hash, generate_password_hash

from db import bounded_int, delete_book, records, save_book, transaction

NAME_PATTERN = re.compile(r'[\w.-]{3,64}')
SORTS = {"title": "title,id", "price": "price,id", "stock": "stock,id"}
NO_USER_HASH = generate_password_hash(secrets.token_urlsafe(24))


def create_app():
    app = Flask(__name__)
    app.logger.setLevel(logging.INFO)
    app.config.update(SECRET_KEY=os.getenv("APP_SECRET") or secrets.token_hex(32),
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1",
                      MAX_CONTENT_LENGTH=32_768)

    @app.context_processor
    def access():
        return {"csrf": csrf_token, "is_admin": session.get("role") == "admin"}

    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    @app.before_request
    def verify_csrf():
        if request.method == "POST":
            token = session.get("csrf", "")
            if not token or not hmac.compare_digest(token, request.form.get("csrf", "")):
                abort(400)

    def authorize(role=None):
        def decorate(func):
            @wraps(func)
            def guarded(*a, **kw):
                if not session.get("username"):
                    if request.path.startswith("/api/"):
                        abort(401)
                    return redirect(url_for("login"))
                if role and session.get("role") != role:
                    abort(403)
                app.logger.info("%s %s actor=%s", request.method, request.path, session["username"])
                return func(*a, **kw)
            return guarded
        return decorate

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            name, password = request.form.get("username", ""), request.form.get("password", "")
            if len(name) <= 64 and len(password) <= 256:
                with transaction() as cur:
                    users = records(cur, "SELECT username,password_hash,role FROM users WHERE username=%s", (name,))
                user = users[0] if users else {}
                record_hash = user.get("password_hash")
                if check_password_hash(record_hash or NO_USER_HASH, password) and record_hash:
                    session.clear()
                    session.update(username=user["username"], role=user["role"])
                    return redirect(url_for("catalog"))
            flash("Перевірте ім’я користувача та пароль.", "error")
        return render_template("login.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name, password = request.form.get("username", "").strip(), request.form.get("password", "")
            if not NAME_PATTERN.fullmatch(name) or not 12 <= len(password) <= 256:
                flash("Ім’я має містити 3–64 літери, цифри або знаки . _ -. Пароль від 12 символів.", "error")
            else:
                try:
                    with transaction(name) as cur:
                        cur.execute("INSERT INTO users(username,password_hash,role) VALUES(%s,%s,'viewer')",
                                    (name, generate_password_hash(password)))
                    flash("Обліковий запис створено. Увійдіть.")
                    return redirect(url_for("login"))
                except pg.DatabaseError:
                    flash("Обліковий запис із таким ім’ям уже існує або базу даних недоступно.", "error")
        return render_template("register.html")


    @app.post("/logout")
    @authorize()
    def logout():
        session.clear()
        return redirect(url_for("login"))

    def catalog_data(cur):
        q = request.args.get("q", "").strip()[:100]
        selected = request.args.get("category", type=int)
        sort = request.args.get("sort", "title")
        order = SORTS.get(sort, SORTS["title"])
        sql = "SELECT * FROM catalog WHERE (title ILIKE %s OR author ILIKE %s OR isbn ILIKE %s)"
        pattern = "%" + q + "%"
        params = [pattern, pattern, pattern]
        if selected is not None:
            sql += " AND category_id=%s"
            params.append(selected)
        return records(cur, sql + " ORDER BY " + order + " LIMIT 200", tuple(params))

    @app.get("/")
    @authorize()
    def catalog():
        with transaction() as cur:
            books = catalog_data(cur)
            categories = records(cur, "SELECT * FROM categories ORDER BY name,id")
        return render_template("catalog.html", books=books, categories=categories)

    @app.route("/book/new", methods=["GET", "POST"])
    @app.route("/book/<int:book_id>", methods=["GET", "POST"])
    @authorize("admin")
    def book(book_id=None):
        if request.method == "POST":
            try:
                with transaction(session["username"]) as cur:
                    save_book(cur, request.form, book_id)
                flash("Дані книги збережено.")
                return redirect(url_for("catalog"))
            except (ValueError, pg.DatabaseError) as error:
                flash(str(error) if isinstance(error, ValueError) else "Перевірте ISBN та пов’язані записи.", "error")
        with transaction() as cur:
            authors = records(cur, "SELECT * FROM authors ORDER BY name,id")
            categories = records(cur, "SELECT * FROM categories ORDER BY name,id")
            current = records(cur, "SELECT * FROM books WHERE id=%s", (book_id,)) if book_id is not None else []
            if book_id is not None and not current:
                abort(404)
        data = request.form if request.method == "POST" else (current[0] if current else {})
        return render_template("book.html", book=data, book_id=book_id, authors=authors, categories=categories)

    @app.post("/book/<int:book_id>/delete")
    @authorize("admin")
    def remove(book_id):
        try:
            with transaction(session["username"]) as cur:
                delete_book(cur, book_id)
            flash("Книгу видалено.")
        except (ValueError, pg.DatabaseError):
            flash("Книгу не знайдено або вона входить до історії продажів.", "error")
        return redirect(url_for("catalog"))

    @app.get("/sales")
    @authorize()
    def sales():
        with transaction() as cur:
            return render_template("sales.html", sales=records(cur, "SELECT * FROM sale_totals ORDER BY id DESC LIMIT 100"),
                                   customers=records(cur, "SELECT * FROM customers ORDER BY id"),
                                   books=records(cur, "SELECT id,title,stock FROM books ORDER BY id"))

    @app.post("/sales/action")
    @authorize("admin")
    def sales_action():
        kind = request.form.get("kind")
        try:
            with transaction(session["username"]) as cur:
                if kind == "open":
                    customer = bounded_int(request.form.get("customer"), 1, 2147483647)
                    cur.execute("INSERT INTO sales(customer_id) VALUES(%s)", (customer,))
                else:
                    sale = bounded_int(request.form.get("sale"), 1, 2147483647)
                    if kind == "add":
                        book_id = bounded_int(request.form.get("book"), 1, 2147483647)
                        qty = bounded_int(request.form.get("quantity"), 1, 1000)
                        cur.execute("CALL add_item(%s,%s,%s)", (sale, book_id, qty))
                    elif kind == "pay":
                        cur.execute("CALL pay_sale(%s)", (sale,))
                    elif kind == "cancel":
                        cur.execute("CALL cancel_sale(%s)", (sale,))
                    else:
                        abort(400)
            flash("Операцію виконано.")
        except (ValueError, pg.DatabaseError):
            flash("Операцію відхилено. Перевірте статус, кількість і залишок.", "error")
        return redirect(url_for("sales"))

    def stats(cur):
        return records(cur, """SELECT created_at::date AS day,sum(total) AS revenue
            FROM sale_totals WHERE status='paid' GROUP BY 1 ORDER BY 1 DESC LIMIT 14""")[::-1]

    @app.get("/statistics")
    @authorize()
    def statistics():
        with transaction() as cur:
            daily = stats(cur)
        peak = max((r["revenue"] for r in daily), default=1)
        return render_template("stats.html", daily=daily, peak=peak)

    @app.get("/audit")
    @authorize("admin")
    def audit():
        with transaction() as cur:
            log = records(cur, """SELECT entity,action,actor,changed_at FROM audit_log
                ORDER BY changed_at DESC,id DESC LIMIT 100""")
        return render_template("audit.html", log=log)

    @app.get("/api/books")
    @authorize()
    def api_books():
        with transaction() as cur:
            return jsonify(catalog_data(cur))

    @app.get("/api/sales/summary")
    @authorize()
    def api_sales():
        with transaction() as cur:
            return jsonify([{"day": item["day"].isoformat(), "revenue": str(item["revenue"])} for item in stats(cur)])

    @app.get("/reports/sales.pdf")
    @authorize()
    def sales_pdf():
        with transaction() as cur:
            daily = stats(cur)
        font = pdf_font()
        buf = io.BytesIO()
        pdf = Canvas(buf, pagesize=A4)
        pdf.setTitle("Книжковий магазин — звіт продажів")
        pdf.setFont(font, 17)
        pdf.drawString(55, 790, "Книжковий магазин — звіт продажів")
        pdf.setFont(font, 10)
        pdf.drawString(55, 762, "Останні 14 днів із оплаченими продажами")
        pdf.drawString(55, 724, "Дата")
        pdf.drawRightString(400, 724, "Виручка, грн")
        y = 700
        for row in daily:
            pdf.drawString(55, y, row["day"].isoformat())
            pdf.drawRightString(400, y, f'{row["revenue"]:.2f}')
            y -= 20
        pdf.drawString(55, y - 10, "Разом")
        pdf.drawRightString(400, y - 10, f'{sum(r["revenue"] for r in daily):.2f}')
        pdf.save()
        buf.seek(0)
        return send_file(buf, mimetype="application/pdf", as_attachment=True, download_name="sales.pdf")

    return app


def pdf_font():
    candidates = [os.getenv("PDF_FONT"), "C:/Windows/Fonts/arial.ttf",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    for path in filter(None, candidates):
        if Path(path).is_file():
            if "Bookshop" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("Bookshop", path))
            return "Bookshop"
    raise RuntimeError("Вкажіть шлях до кириличного TTF у PDF_FONT.")


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")))

