BEGIN;
INSERT INTO categories(name) VALUES ('Класика'),('Фентезі'),('Детектив'),('Історія'),('Поезія'),('Наука'),('Діти'),('Мистецтво'),('Бізнес'),('Подорожі');
INSERT INTO authors(name) VALUES ('Іван Франко'),('Анна Лісова'),('Олег Коваль'),('Ірина Східна'),('Леся Українка'),('Данило Марченко'),('Олена Клен'),('Марта Зоря'),('Тарас Нечай'),('Софія Горова');
INSERT INTO books(category_id,author_id,title,isbn,price,stock) VALUES
(1,1,'Захар Беркут','9780000000101',320,25),(2,2,'Срібний ліс','9780000000102',480,18),
(3,3,'Тиша біля вокзалу','9780000000103',390,16),(4,4,'Міста та пам’ять','9780000000104',550,17),
(5,5,'Лісова пісня','9780000000105',290,24),(6,6,'Мала книжка про космос','9780000000106',410,15),
(7,7,'Чому світиться море','9780000000107',260,19),(8,8,'Як дивитися на картини','9780000000108',610,12),
(9,9,'План на рік','9780000000109',440,14),(10,10,'Стежками Карпат','9780000000110',370,22);
INSERT INTO customers(name,email)
SELECT 'Покупець '||n,'customer'||n||'@example.test' FROM generate_series(1,10) n;
INSERT INTO users(username,role)
SELECT 'fixture'||n,'viewer' FROM generate_series(1,10) n;
DO $$
DECLARE n integer;
DECLARE sale integer;
BEGIN
    FOR n IN 1..10 LOOP
        INSERT INTO sales(customer_id,created_at) VALUES(n,now()-(10-n)*interval '1 day') RETURNING id INTO sale;
        CALL add_item(sale,n,1+(n%3));
        CALL pay_sale(sale);
    END LOOP;
END;
$$;
COMMIT;
