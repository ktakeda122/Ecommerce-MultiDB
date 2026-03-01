import mysql.connector
from pymongo import MongoClient
import redis
from neo4j import GraphDatabase

# ==========================================
# Database connection
# ==========================================
# MySQL
MYSQL_HOST = 'localhost'
MYSQL_USER = 'root'
MYSQL_PASSWORD = 'password'
MYSQL_DB = 'mysql'           # For testing (existing DB)

# MongoDB
MONGO_URI = 'mongodb://localhost:27017/'

# Redis (running Ubuntu on WSL, you can connect to localhost)
REDIS_HOST = 'localhost'
REDIS_PORT = 6379

# Neo4j
NEO4J_URI = 'bolt://localhost:7687' # or 'neo4j://localhost:7687'
NEO4J_USER = 'neo4j' 
NEO4J_PASSWORD = 'password' 

# ==========================================
# Defining test function
# ==========================================
def test_mysql():
    print("--- Testing MySQL ---")
    try:
        conn = mysql.connector.connect(
            host=MYSQL_HOST,
            user=MYSQL_USER,
            password=MYSQL_PASSWORD,
            database=MYSQL_DB
        )
        if conn.is_connected():
            cursor = conn.cursor()
            cursor.execute("SELECT VERSION()")
            version = cursor.fetchone()
            print(f"✅ MySQL Connection successful! Version: {version[0]}")
            cursor.close()
            conn.close()
    except Exception as e:
        print(f"❌ MySQL Connection failed: {e}")

def test_mongodb():
    print("\n--- Testing MongoDB ---")
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
        info = client.server_info()
        print(f"✅ MongoDB Connection successful! Version: {info.get('version')}")
    except Exception as e:
        print(f"❌ MongoDB Connection failed: {e}")

def test_redis():
    print("\n--- Testing Redis ---")
    try:
        r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=0, decode_responses=True)
        response = r.ping()
        if response:
            print("✅ Redis Connection successful!(PONG received)")
    except Exception as e:
        print(f"❌ Redis Connection failed: {e}")

def test_neo4j():
    print("\n--- Testing Neo4j ---")
    try:
        driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
        driver.verify_connectivity()
        print("✅ Neo4j Connection successful!")
        driver.close()
    except Exception as e:
        print(f"❌ Neo4j Connection failed: {e}")

# ==========================================
# Main Execution Block
# ==========================================
if __name__ == "__main__":
    print("Starts a database connection test...\n")
    test_mysql()
    test_mongodb()
    test_redis()
    test_neo4j()
    print("\nTest completed!")