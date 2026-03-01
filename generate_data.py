import random
import time
from faker import Faker
import mysql.connector
from pymongo import MongoClient
import redis
from neo4j import GraphDatabase

fake = Faker()

# ==========================================
# 1. Setting the amount of data
# ==========================================
NUM_USERS = 1000
NUM_PRODUCTS = 5000
NUM_ORDERS = 100000
NUM_EVENTS = 500000

# ==========================================
# 2. Database Connection Settings
# ==========================================
MYSQL_CONFIG = {'host': 'localhost', 'user': 'root', 'password': 'password', 'database': 'ecommerce_db'}
MONGO_URI = 'mongodb://localhost:27017/'
REDIS_CONFIG = {'host': 'localhost', 'port': 6379, 'db': 0, 'decode_responses': True}
NEO4J_URI = 'bolt://localhost:7687'
NEO4J_AUTH = ('neo4j', 'password')
NEO4J_DB = 'ecommercedb' 

def generate_data():
    print("--- Data generation and initialization will begin ---")
    start_time = time.time()

    mysql_conn = mysql.connector.connect(**MYSQL_CONFIG)
    mysql_cursor = mysql_conn.cursor()
    mongo_client = MongoClient(MONGO_URI)
    mongo_db = mongo_client['ecommerce_db']
    redis_client = redis.Redis(**REDIS_CONFIG)
    neo4j_driver = GraphDatabase.driver(NEO4J_URI, auth=NEO4J_AUTH)

    # ==========================================
    # Complete database reset process
    # ==========================================
    print("Cleaning up existing data (preventing duplication)....")
    # Empty Neo4j
    with neo4j_driver.session(database=NEO4J_DB) as session:
        session.run("MATCH (n) DETACH DELETE n")
    
    # Delete MySQL tables to recreate them
    mysql_cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
    for table in ['order_items', 'orders', 'inventory', 'users']:
        mysql_cursor.execute(f"DROP TABLE IF EXISTS {table}")
    mysql_cursor.execute("SET FOREIGN_KEY_CHECKS = 1")

    # --- A. MySQL: Table Creation ---
    mysql_cursor.execute("""
        CREATE TABLE users (
            user_id INT PRIMARY KEY, name VARCHAR(255), email VARCHAR(255), created_at TIMESTAMP
        )
    """)
    mysql_cursor.execute("""
        CREATE TABLE inventory (
            product_id INT PRIMARY KEY, price DECIMAL(10,2), stock_count INT
        )
    """)
    mysql_cursor.execute("""
        CREATE TABLE orders (
            order_id INT PRIMARY KEY, user_id INT, total_amount DECIMAL(10,2), status VARCHAR(50), order_date TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        )
    """)
    mysql_cursor.execute("""
        CREATE TABLE order_items (
            order_id INT, product_id INT, quantity INT, price DECIMAL(10,2),
            FOREIGN KEY (order_id) REFERENCES orders(order_id),
            FOREIGN KEY (product_id) REFERENCES inventory(product_id)
        )
    """)

    # --- B. User generation ---
    print("Generating user data...")
    users_data = [(i, fake.name(), fake.email(), fake.date_time_this_year()) for i in range(1, NUM_USERS + 1)]
    mysql_cursor.executemany("INSERT INTO users (user_id, name, email, created_at) VALUES (%s, %s, %s, %s)", users_data)
    mysql_conn.commit()

    # Since starting from scratch, use the faster CREATE instead of MERGE.
    with neo4j_driver.session(database=NEO4J_DB) as session:
        session.run("UNWIND $users AS u CREATE (n:User {user_id: u[0], name: u[1]})", users=users_data)

    # --- C. Product Generation ---
    print("Generating product data...")
    categories = ['headphones', 'dresses', 'vases', 'electronics', 'apparel']
    # A fixed list of lowercase letters is provided to make it easier to find in searches.
    colors = ['blue', 'red', 'black', 'white', 'green', 'yellow']
    sizes = ['small', 'medium', 'large', 'xl']
    
    inventory_data = []
    mongo_products = []
    
    for i in range(1, NUM_PRODUCTS + 1):
        cat = random.choice(categories)
        price = round(random.uniform(10.0, 500.0), 2)
        stock = random.randint(0, 100)
        inventory_data.append((i, price, stock))
        
        # Assigning the correct attributes to each category
        attributes = {}
        if cat in ['dresses', 'apparel']:
            attributes = {
                "color": random.choice(colors),
                "size": random.choice(sizes),
                "material": fake.word()
            }
        elif cat in ['headphones', 'electronics']:
            attributes = {
                "battery_life": f"{random.randint(5, 40)}h",
                "connectivity": random.choice(['Bluetooth', 'Wired'])
            }
        else: # vases
            attributes = {
                "color": random.choice(colors),
                "material": "ceramic"
            }

        mongo_products.append({
            "product_id": i,
            "name": fake.word() + " " + cat,
            "category": cat,
            "attributes": attributes,
            "description": fake.sentence()
        })

    mysql_cursor.executemany("INSERT INTO inventory (product_id, price, stock_count) VALUES (%s, %s, %s)", inventory_data)
    mysql_conn.commit()
    
    mongo_db.products.drop()
    mongo_db.products.insert_many(mongo_products)

    with neo4j_driver.session(database=NEO4J_DB) as session:
        session.run("UNWIND $prods AS p CREATE (n:Product {product_id: p[0], category: p[1]})", 
                    prods=[(p['product_id'], p['category']) for p in mongo_products])
        # Neo4j indexes are also created automatically here.
        session.run("CREATE INDEX product_category_idx IF NOT EXISTS FOR (p:Product) ON (p.category)")

    # --- D. Order Generation---
    print("Generating order data...")
    orders_data = []
    order_items_data = []
    neo4j_purchases = []

    for i in range(1, NUM_ORDERS + 1):
        user_id = random.randint(1, NUM_USERS)
        status = random.choice(['Completed', 'Processing', 'Returned'])
        order_date = fake.date_time_this_year()
        
        num_items = random.randint(1, 5)
        total_amount = 0
        for _ in range(num_items):
            product_id = random.randint(1, NUM_PRODUCTS)
            qty = random.randint(1, 3)
            price = inventory_data[product_id-1][1]
            total_amount += float(price) * qty
            order_items_data.append((i, product_id, qty, price))
            neo4j_purchases.append({"user_id": user_id, "product_id": product_id})

        orders_data.append((i, user_id, total_amount, status, order_date))

    # Chunk inserts to prevent MySQL memory overflow
    chunk_size = 10000
    for i in range(0, len(orders_data), chunk_size):
        mysql_cursor.executemany("INSERT INTO orders VALUES (%s, %s, %s, %s, %s)", orders_data[i:i+chunk_size])
    for i in range(0, len(order_items_data), chunk_size):
        mysql_cursor.executemany("INSERT INTO order_items VALUES (%s, %s, %s, %s)", order_items_data[i:i+chunk_size])
    mysql_conn.commit()

    with neo4j_driver.session(database=NEO4J_DB) as session:
        session.run("""
            UNWIND $purchases AS p 
            MATCH (u:User {user_id: p.user_id})
            MATCH (prod:Product {product_id: p.product_id})
            MERGE (u)-[:PURCHASED]->(prod)
        """, purchases=neo4j_purchases)

    # --- E. User Event Generation ---
    print("Generating user behavior log...")
    events = []
    event_types = ['view', 'click', 'search', 'add_to_cart']
    for _ in range(NUM_EVENTS):
        events.append({
            "user_id": random.randint(1, NUM_USERS),
            "event_type": random.choice(event_types),
            "product_id": random.randint(1, NUM_PRODUCTS) if random.random() > 0.2 else None,
            # Changed this_month to this_year to ensure data from 6 months ago is included
            "timestamp": fake.date_time_this_year() 
        })
    mongo_db.events.drop()
    mongo_db.events.insert_many(events)

    # --- F. Cart state (Redis) ---
    print("Generating Redis Cart...")
    redis_client.flushdb()
    for u in range(1, NUM_USERS // 10):
        cart_key = f"cart:user:{u}"
        for _ in range(random.randint(1, 4)):
            redis_client.hset(cart_key, mapping={str(random.randint(1, NUM_PRODUCTS)): random.randint(1, 3)})
        redis_client.expire(cart_key, 3600)

    print(f"--- Done! Time required: {time.time() - start_time:.2f} seconds ---")

    mysql_cursor.close()
    mysql_conn.close()
    neo4j_driver.close()

if __name__ == "__main__":
    generate_data()