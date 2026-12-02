-- 1. Асортимент із невеликим залишком
SELECT title, stock FROM catalog WHERE stock < 16 ORDER BY stock, id;
-- 2. Каталог з авторами та категоріями
SELECT title, author, category, price FROM catalog ORDER BY category, title;
-- 3. Клієнти та кількість продажів, включно з нулем
SELECT c.name, count(s.id) AS sales
FROM customers c LEFT JOIN sales s ON s.customer_id=c.id
GROUP BY c.id ORDER BY c.id;
-- 4. Оплачені продажі дорожчі за середній чек
SELECT id, total FROM sale_totals
WHERE status='paid' AND total>(SELECT avg(total) FROM sale_totals WHERE status='paid')
ORDER BY total DESC,id;
-- 5. Найдорожча книга кожної категорії
SELECT DISTINCT ON (category_id) category,title,price
FROM catalog ORDER BY category_id,price DESC,id;
-- 6. Виручка та накопичувальний підсумок за днями
WITH daily AS (
    SELECT created_at::date AS sales_day,sum(total) AS revenue
    FROM sale_totals WHERE status='paid' GROUP BY 1
)
SELECT *,sum(revenue) OVER(ORDER BY sales_day) AS running_revenue FROM daily ORDER BY sales_day;
-- 7. Кількість проданих книг і виручка за категоріями
SELECT c.name,sum(i.quantity) AS copies,sum(i.quantity*i.unit_price) AS revenue
FROM sale_items i JOIN sales s ON s.id=i.sale_id JOIN books b ON b.id=i.book_id
JOIN categories c ON c.id=b.category_id WHERE s.status='paid'
GROUP BY c.id ORDER BY revenue DESC,c.id;
-- 8. Повторні замовлення та середній чек
SELECT customer,count(*) AS paid_sales,round(avg(total),2) AS average_total
FROM sale_totals WHERE status='paid' GROUP BY customer_id,customer
HAVING count(*) >= 2 ORDER BY paid_sales DESC,customer_id;
