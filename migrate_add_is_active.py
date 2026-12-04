"""Safe migration: add is_active column to users table if it doesn't exist.

This script ONLY adds a column. It does NOT drop any tables or delete any data.
Run with: python migrate_add_is_active.py
"""
from app import app, db

with app.app_context():
    # Check if column already exists
    result = db.session.execute(db.text("SHOW COLUMNS FROM users LIKE 'is_active'")).fetchone()
    if result:
        print("Column 'is_active' already exists. No migration needed.")
    else:
        # Add the column with a default value of 1 (active)
        db.session.execute(db.text(
            "ALTER TABLE users ADD COLUMN is_active TINYINT(1) NOT NULL DEFAULT 1 AFTER role"
        ))
        db.session.commit()
        print("Column 'is_active' added successfully.")

    # Verify
    columns = db.session.execute(db.text("SHOW COLUMNS FROM users")).fetchall()
    print("\nCurrent users table columns:")
    for col in columns:
        print(f"  {col[0]} - {col[1]}")