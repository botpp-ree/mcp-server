import sqlite3

DB_PATH = "mcp_server/stocks.db"  # relative path to your DB

def inspect_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # List all tables
    print("📌 Tables in database:")
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = cursor.fetchall()
    for t in tables:
        print(" -", t[0])

    # Show schema of each table
    print("\n📌 Table schemas:")
    for t in tables:
        table_name = t[0]
        print(f"\nSchema for {table_name}:")
        cursor.execute(f"PRAGMA table_info({table_name});")
        for row in cursor.fetchall():
            print(row)

    # Preview first 5 rows of each table
    print("\n📌 Sample data:")
    for t in tables:
        table_name = t[0]
        print(f"\nData from {table_name}:")
        cursor.execute(f"SELECT * FROM {table_name};")
        rows = cursor.fetchall()
        for r in rows:
            print(r)

    conn.close()

if __name__ == "__main__":
    inspect_db()
