import argparse
import getpass

from werkzeug.security import generate_password_hash

from db import delete_book, records, save_book, transaction


def main():
    parser = argparse.ArgumentParser(description="Консоль книжкового магазину")
    commands = parser.add_subparsers(dest="action", required=True)
    listing = commands.add_parser("list")
    listing.add_argument("--search", default="")
    for action in ("add", "edit"):
        p = commands.add_parser(action)
        if action == "edit":
            p.add_argument("id", type=int)
        for key in ("title", "isbn", "price", "stock", "author_id", "category_id"):
            p.add_argument(key)
    delete = commands.add_parser("delete")
    delete.add_argument("id", type=int)
    user = commands.add_parser("create-user")
    user.add_argument("username")
    user.add_argument("role", choices=["viewer", "admin"])
    args = parser.parse_args()
    try:
        with transaction("cli") as cur:
            if args.action == "list":
                for row in records(cur, """SELECT id,title,price,stock FROM catalog
                        WHERE title ILIKE %s ORDER BY id""", ("%"+args.search+"%",)):
                    print("{id:>3} | {title} | {price:.2f} грн | залишок {stock}".format(**row))
            elif args.action in ("add", "edit"):
                print("ID книги:", save_book(cur, vars(args), getattr(args, "id", None)))
            elif args.action == "delete":
                delete_book(cur, args.id)
                print("Книгу видалено.")
            else:
                if not args.username.strip() or len(args.username) > 64:
                    raise ValueError("Ім’я користувача має містити від 1 до 64 символів.")
                password = getpass.getpass("Пароль (від 12 символів): ")
                if len(password) < 12 or len(password) > 256:
                    raise ValueError("Пароль має містити 12–256 символів.")
                cur.execute("INSERT INTO users(username,password_hash,role) VALUES(%s,%s,%s)",
                            (args.username, generate_password_hash(password), args.role))
                print("Обліковий запис створено.")
    except Exception as exc:
        parser.exit(1, f"Операцію скасовано. {exc}\n")


if __name__ == "__main__":
    main()
