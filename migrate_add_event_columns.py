"""Safe migration: add missing columns to the events table if they don't exist.

This script ONLY adds columns. It does NOT drop any tables or delete any data.
Run with: python migrate_add_event_columns.py
"""
from app import app, db

with app.app_context():
    # Check current columns
    result = db.session.execute(db.text("SHOW COLUMNS FROM events")).fetchall()
    existing = [r[0] for r in result]
    print("Current events columns:", existing)

    additions = [
        ("start_time", "DATETIME"),
        ("end_time", "DATETIME"),
        ("required_skills", "TEXT"),
        ("volunteer_count", "INT NOT NULL DEFAULT 0"),
        ("status", "VARCHAR(20) NOT NULL DEFAULT 'Active'"),
    ]

    for col_name, col_type in additions:
        if col_name in existing:
            print(f"Column '{col_name}' already exists. Skipping.")
        else:
            db.session.execute(db.text(
                f"ALTER TABLE events ADD COLUMN {col_name} {col_type}"
            ))
            db.session.commit()
            print(f"Column '{col_name}' added successfully.")

    # Create only the new feature tables. Existing tables and records are retained.
    db.create_all()
    print("New feature tables created/verified without altering existing records.")

    # Verify
    columns = db.session.execute(db.text("SHOW COLUMNS FROM events")).fetchall()
    print("\nFinal events columns:")
    for col in columns:
        print(f"  {col[0]} - {col[1]}")