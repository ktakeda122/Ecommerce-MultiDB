import time
import mysql.connector
from pymongo import MongoClient
import redis
from neo4j import GraphDatabase
from datetime import datetime, timedelta

# ==========================================
# Database Connection Settings
# ==========================================
MYSQL_CONFIG = {'host': 'localhost', 'user': 'root', 'password': 'password', 'database': 'ecommerce_db'}
MONGO_URI = 'mongodb://localhost:27017/'
REDIS_CONFIG = {'host': 'localhost', 'port': 6379, 'db': 0, 'decode_responses': True}
NEO4J_URI = 'bolt://localhost:7687'
NEO4J_AUTH = ('neo4j', 'password') 
NEO4J_DB = 'ecommercedb' 

# Assume Sarah's account is User ID 1
TARGET_USER_ID = 1

def measure_time(query_num, description, func):
    """helper function that measures execution time and issues a warning if it exceeds 2 seconds"""
    print(f"\n--- Query {query_num}: {description} ---")
    start_time = time.time()
    try:
        result = func()
        elapsed = time.time() - start_time
        status = "✅ OK" if elapsed <= 2.0 else "⚠️ Exceeds 2 seconds (needs optimization)"
        print(f"Result Preview: {str(result)[:100]}...")
        print(f"Execution time: {elapsed:.4f} second {status}")
    except Exception as e:
        print(f"❌ error occurred: {e}")

def run_evaluations():
    # Connection Initialization
    mysql_conn = mysql.connector.connect(**MYSQL_CONFIG)
    mysql_cursor = mysql_conn.cursor(dictionary=True)
    mongo_db = MongoClient(MONGO_URI)['ecommerce_db']
    redis_client = redis.Redis(**REDIS_CONFIG)
    neo4j_driver = GraphDatabase.driver(NEO4J_URI, auth=NEO4J_AUTH)

    # ---------------------------------------------------------
    # 13 query implementations
    # ---------------------------------------------------------

    # 1. All products and attributes in the Fashion category (MongoDB)
    def q1():
        # When generating data, items created with 'dresses', 'apparel', etc. are considered as fashion.
        return list(mongo_db.products.find({"category": {"$in": ["dresses", "apparel"]}}, {"_id": 0}).limit(5))
    measure_time(1, "Fashion category products", q1)

    # 2. Sarah's last 5 viewed items in the last 6 months (MongoDB)
    def q2():
        six_months_ago = datetime.now() - timedelta(days=180)
        return list(mongo_db.events.find(
            {"user_id": TARGET_USER_ID, "event_type": "view", "timestamp": {"$gte": six_months_ago}},
            {"_id": 0, "product_id": 1}
        ).sort("timestamp", -1).limit(5))
    measure_time(2, "Sarah's last 5 views", q2)

    # 3. Low Stock Items (MySQL)
    def q3():
        mysql_cursor.execute("SELECT product_id, stock_count FROM inventory WHERE stock_count < 5 LIMIT 5")
        return mysql_cursor.fetchall()
    measure_time(3, "Acquiring low stock items (less than 5 units)", q3)

    # 4. Blue or large size in the Fashion category (MongoDB)
    def q4():
        return list(mongo_db.products.find({
            "category": {"$in": ["dresses", "apparel"]},
            "$or": [{"attributes.color": "blue"}, {"attributes.size": "large"}]
        }, {"_id": 0}).limit(5))
    measure_time(4, "Filter by color (blue) or size (L)", q4)

    # 5. Ranking of number of views of each product page (MongoDB)
    def q5():
        pipeline = [
            {"$match": {"event_type": "view"}},
            {"$group": {"_id": "$product_id", "views": {"$sum": 1}}},
            {"$sort": {"views": -1}},
            {"$limit": 5}
        ]
        return list(mongo_db.events.aggregate(pipeline))
    measure_time(5, "Popularity ranking of product views", q5)

    # 6. Recent search keyword frequency and time period summary (MongoDB)
    def q6():
        pipeline = [
            {"$match": {"event_type": "search"}},
            {"$group": {"_id": {"hour": {"$hour": "$timestamp"}}, "count": {"$sum": 1}}},
            {"$sort": {"count": -1}},
            {"$limit": 5}
        ]
        return list(mongo_db.events.aggregate(pipeline))
    measure_time(6, "Search keyword frequency by time period", q6)

    # 7. Get cart information (Redis)
    def q7():
        # Get cart information from a hash in Redis
        cart_key = f"cart:user:{TARGET_USER_ID}"
        return redis_client.hgetall(cart_key)
    measure_time(7, "Obtaining cart information (Redis)", q7)

    # 8. Sarah's complete order history and details (MySQL)
    def q8():
        query = """
            SELECT o.order_id, o.status, o.total_amount, oi.product_id, oi.quantity 
            FROM orders o 
            JOIN order_items oi ON o.order_id = oi.order_id 
            WHERE o.user_id = %s LIMIT 5
        """
        mysql_cursor.execute(query, (TARGET_USER_ID,))
        return mysql_cursor.fetchall()
    measure_time(8, "Sarah's complete order and item details", q8)

    # 9. Returned Items and Status (MySQL)
    def q9():
        query = "SELECT order_id, total_amount, status FROM orders WHERE user_id = %s AND status = 'Returned' LIMIT 5"
        mysql_cursor.execute(query, (TARGET_USER_ID,))
        return mysql_cursor.fetchall()
    measure_time(9, "Returned Items and Refund Status", q9)

    # 10. Sarah's average number of days between purchases (MySQL)
    def q10():
        query = """
            SELECT AVG(DATEDIFF(next_order, order_date)) as avg_days_between
            FROM (
                SELECT order_date, LEAD(order_date) OVER (ORDER BY order_date) as next_order
                FROM orders WHERE user_id = %s
            ) t WHERE next_order IS NOT NULL
        """
        mysql_cursor.execute(query, (TARGET_USER_ID,))
        return mysql_cursor.fetchone()
    measure_time(10, "Sarah's average number of days between purchases", q10)

    # 11. Cart abandonment rate calculation for the last 30 days (MongoDB & MySQL hybrid)
    def q11():
        thirty_days_ago = datetime.now() - timedelta(days=30)
        
        # ① Get the number of "add_to_cart" events from MongoDB for the last 30 days
        cart_adds = mongo_db.events.count_documents({
            "event_type": "add_to_cart",
            "timestamp": {"$gte": thirty_days_ago}
        })
        
        # ② Get the number of orders for the past 30 days from MySQL
        mysql_cursor.execute(
            "SELECT COUNT(order_id) as total_orders FROM orders WHERE order_date >= %s", 
            (thirty_days_ago,)
        )
        # Use dictionary=True cursor to get by key
        orders_count = mysql_cursor.fetchone()['total_orders'] 
        
        # ③ Calculating cart abandonment rate
        if cart_adds == 0:
            abandonment_rate = 0.0
        else:
            # Calculate the cart abandonment rate as the ratio of the number of orders to the number of items added to the cart
            rate = 1.0 - (orders_count / cart_adds)
            # * Correction to prevent the reversal phenomenon where the number of orders exceeds the number of orders due to the randomness of the dummy data
            abandonment_rate = max(0.0, rate) 
            
        return {
            "cart_adds_30d": cart_adds,
            "orders_30d": orders_count,
            "abandonment_rate": f"{abandonment_rate * 100:.2f}%"
        }
    measure_time(11, "Cart abandonment rate in the last 30 days", q11)

    # 12. Top 3 products most likely to be purchased with headphones (Neo4j)
    def q12():
        # with neo4j_driver.session(database=NEO4J_DB) as session:
        #     session.run("CREATE INDEX product_category_idx IF NOT EXISTS FOR (p:Product) ON (p.category)")

        cypher_query = """
            // 1. Identifying users who purchased headphones (using indexes)
            MATCH (:Product {category: 'headphones'})<-[:PURCHASED]-(u:User)
            WITH DISTINCT u
            
            // 2. Track the user's entire purchase history
            MATCH (u)-[:PURCHASED]->(p2:Product)
            
            // 3. Aggregate data at the node itself before filtering (Eager Aggregation)
            WITH p2, count(u) AS freq
            
            // 4. After counting (maximum of 5,000 total products), exclude headphones.
            WHERE p2.category <> 'headphones'
            
            // 5. Sort and get the top 3
            ORDER BY freq DESC 
            LIMIT 3
            
            // 6. Finally, extract the ID
            RETURN p2.product_id AS product_id, freq
        """
        with neo4j_driver.session(database=NEO4J_DB) as session:
            result = session.run(cypher_query)
            return [{"product_id": record["product_id"], "freq": record["freq"]} for record in result]
    measure_time(12, "Top 3 products purchased together with headphones", q12)

    # 13. Days since last purchase and total orders per user (MySQL)
    def q13():
        query = """
            SELECT user_id, DATEDIFF(NOW(), MAX(order_date)) as days_since_last_purchase, COUNT(order_id) as total_orders
            FROM orders GROUP BY user_id LIMIT 5
        """
        mysql_cursor.execute(query)
        return mysql_cursor.fetchall()
    measure_time(13, "Last purchase date and total number of orders for each user", q13)

    # Close Processing
    mysql_cursor.close()
    mysql_conn.close()
    neo4j_driver.close()

if __name__ == "__main__":
    run_evaluations()