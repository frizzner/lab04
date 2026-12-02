import os
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation

import pg8000.dbapi as pg


@contextmanager
def transaction(actor=None):
    conn = pg.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"), port=int(os.getenv("DB_PORT", "5544")),
        database=os.getenv("DB_NAME", "bookshop"), user=os.getenv("DB_USER", "bookshop"),
        password=os.environ["DB_PASSWORD"], timeout=10,
    )
    cursor = conn.cursor()
    try:
        if actor:
            cursor.execute("SELECT set_config('bookshop.actor', %s, true)", (actor,))
        yield cursor
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def records(cursor, sql, params=()):
    cursor.execute(sql, params)
    names = [item[0] for item in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def bounded_int(value, low, high):
    try:
        number = int(str(value))
    except (TypeError, ValueError) as exc:
        raise ValueError("Потрібно вказати ціле число.") from exc
    if not low <= number <= high:
        raise ValueError(f"Число має бути в межах {low}–{high}.")
    return number


def book_values(data):
    title, isbn = data.get("title", "").strip(), data.get("isbn", "").strip()
    if not 1 <= len(title) <= 160 or len(isbn) != 13 or not all("0" <= c <= "9" for c in isbn):
        raise ValueError("Вкажіть назву та ISBN із 13 цифр.")
    try:
        price = Decimal(data.get("price", "").replace(",", "."))
        if not price.is_finite() or not Decimal(0) < price <= Decimal("99999999.99") or price != price.quantize(Decimal(".01")):
            raise InvalidOperation()
    except InvalidOperation as exc:
        raise ValueError("Вкажіть додатну ціну з точністю до копійок.") from exc
    return (title, isbn, price, bounded_int(data.get("stock"), 0, 1_000_000),
            bounded_int(data.get("author_id"), 1, 2147483647),
            bounded_int(data.get("category_id"), 1, 2147483647))


def save_book(cursor, data, book_id=None):
    args = book_values(data)
    if book_id is None:
        return records(cursor, """INSERT INTO books(title,isbn,price,stock,author_id,category_id)
            VALUES(%s,%s,%s,%s,%s,%s) RETURNING id""", args)[0]["id"]
    cursor.execute("""UPDATE books SET title=%s,isbn=%s,price=%s,stock=%s,author_id=%s,category_id=%s
        WHERE id=%s""", (*args, book_id))
    if cursor.rowcount != 1:
        raise ValueError("Книгу не знайдено.")
    return book_id


def delete_book(cursor, book_id):
    cursor.execute("DELETE FROM books WHERE id=%s", (book_id,))
    if cursor.rowcount != 1:
        raise ValueError("Книгу не знайдено.")
