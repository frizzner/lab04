BEGIN;
CREATE TABLE categories (id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY, name text NOT NULL UNIQUE CHECK (length(trim(name)) BETWEEN 1 AND 80));
CREATE TABLE authors (id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY, name text NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 120));
CREATE TABLE books (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    category_id integer NOT NULL REFERENCES categories,
    author_id integer NOT NULL REFERENCES authors,
    title text NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 160),
    isbn text NOT NULL UNIQUE CHECK (isbn ~ '^[0-9]{13}$'),
    price numeric(10,2) NOT NULL CHECK (price > 0),
    stock integer NOT NULL CHECK (stock >= 0)
);
CREATE TABLE customers (id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 120), email text NOT NULL UNIQUE);
CREATE TABLE sales (id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id integer NOT NULL REFERENCES customers,
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','paid','cancelled')),
    created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE sale_items (sale_id integer NOT NULL REFERENCES sales, book_id integer NOT NULL REFERENCES books,
    quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 1000),
    unit_price numeric(10,2) NOT NULL CHECK (unit_price > 0), PRIMARY KEY(sale_id, book_id));
CREATE TABLE users (id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username text NOT NULL UNIQUE, password_hash text,
    role text NOT NULL CHECK (role IN ('admin','viewer')));
CREATE TABLE audit_log (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, entity text NOT NULL,
    action text NOT NULL, actor text NOT NULL, changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    old_data jsonb, new_data jsonb);

CREATE INDEX books_category_title ON books(category_id,title,id);
CREATE INDEX books_author ON books(author_id);
CREATE INDEX sales_customer ON sales(customer_id);
CREATE INDEX sales_paid_date ON sales(created_at) WHERE status='paid';
CREATE INDEX items_book ON sale_items(book_id);
CREATE INDEX audit_recent ON audit_log(changed_at DESC,id DESC);

CREATE FUNCTION record_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO audit_log(entity,action,actor,old_data,new_data)
    VALUES (TG_TABLE_NAME,TG_OP,COALESCE(NULLIF(current_setting('bookshop.actor',true),''),session_user),
        CASE WHEN TG_OP <> 'INSERT' THEN to_jsonb(OLD)-'password_hash' END,
        CASE WHEN TG_OP <> 'DELETE' THEN to_jsonb(NEW)-'password_hash' END);
    RETURN NULL;
END;
$$;

CREATE FUNCTION prevent_closed_sale_edit() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE sale_state text;
BEGIN
    IF TG_OP='UPDATE' AND NEW.sale_id<>OLD.sale_id THEN
        RAISE EXCEPTION 'Cannot move item between sales';
    END IF;
    SELECT status INTO sale_state FROM sales
    WHERE id=CASE WHEN TG_OP='DELETE' THEN OLD.sale_id ELSE NEW.sale_id END
    FOR UPDATE;
    IF sale_state IS DISTINCT FROM 'open' THEN
        RAISE EXCEPTION 'Only open sales can be edited';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER validate_sale_item BEFORE INSERT OR UPDATE OR DELETE ON sale_items
FOR EACH ROW EXECUTE FUNCTION prevent_closed_sale_edit();

DO $$
DECLARE name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['authors','categories','books','customers','sales','sale_items','users']
    LOOP
        EXECUTE format('CREATE TRIGGER audit_change AFTER INSERT OR UPDATE OR DELETE ON %I
            FOR EACH ROW EXECUTE FUNCTION record_change()',name);
    END LOOP;
END;
$$;

CREATE PROCEDURE add_item(p_sale integer,p_book integer,p_qty integer)
LANGUAGE plpgsql AS $$
DECLARE sale_state text;
DECLARE current_price numeric;
BEGIN
    IF p_qty IS NULL OR p_qty NOT BETWEEN 1 AND 1000 THEN RAISE EXCEPTION 'Invalid quantity'; END IF;
    SELECT status INTO sale_state FROM sales WHERE id=p_sale FOR UPDATE;
    IF sale_state IS DISTINCT FROM 'open' THEN RAISE EXCEPTION 'Unknown or closed sale'; END IF;
    UPDATE books SET stock=stock-p_qty WHERE id=p_book AND stock>=p_qty
    RETURNING price INTO current_price;
    IF NOT FOUND THEN RAISE EXCEPTION 'Not enough stock'; END IF;
    INSERT INTO sale_items VALUES (p_sale,p_book,p_qty,current_price)
    ON CONFLICT(sale_id,book_id) DO UPDATE SET quantity=sale_items.quantity+EXCLUDED.quantity;
END;
$$;

CREATE PROCEDURE pay_sale(p_sale integer) LANGUAGE plpgsql AS $$
DECLARE sale_state text;
BEGIN
    SELECT status INTO sale_state FROM sales WHERE id=p_sale FOR UPDATE;
    IF sale_state IS DISTINCT FROM 'open' THEN RAISE EXCEPTION 'Unknown or closed sale'; END IF;
    IF NOT EXISTS(SELECT FROM sale_items WHERE sale_id=p_sale) THEN RAISE EXCEPTION 'Sale is empty'; END IF;
    UPDATE sales SET status='paid' WHERE id=p_sale;
END;
$$;

CREATE PROCEDURE cancel_sale(p_sale integer) LANGUAGE plpgsql AS $$
DECLARE sale_state text;
DECLARE line record;
BEGIN
    SELECT status INTO sale_state FROM sales WHERE id=p_sale FOR UPDATE;
    IF sale_state IS DISTINCT FROM 'open' THEN RAISE EXCEPTION 'Unknown or closed sale'; END IF;
    FOR line IN SELECT book_id,quantity FROM sale_items WHERE sale_id=p_sale ORDER BY book_id
    LOOP
        UPDATE books SET stock=stock+line.quantity WHERE id=line.book_id;
    END LOOP;
    UPDATE sales SET status='cancelled' WHERE id=p_sale;
END;
$$;

CREATE VIEW catalog AS
SELECT b.*,a.name AS author,c.name AS category
FROM books b JOIN authors a ON a.id=b.author_id JOIN categories c ON c.id=b.category_id;
CREATE VIEW sale_totals AS
SELECT s.id,s.customer_id,c.name AS customer,s.status,s.created_at,
       COALESCE(sum(i.quantity*i.unit_price),0) AS total
FROM sales s JOIN customers c ON c.id=s.customer_id LEFT JOIN sale_items i ON i.sale_id=s.id
GROUP BY s.id,c.name;
COMMIT;
