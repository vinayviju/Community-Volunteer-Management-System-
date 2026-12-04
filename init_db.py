"""Database initialization script - SAFE version.

Creates tables if they don't exist. Does NOT drop any tables or delete data.
Run with: python init_db.py
"""
import os

from app import app, db, User

with app.app_context():
    # Create tables only if they don't exist (safe operation)
    db.create_all()
    print("Tables created/verified (no data was deleted).")

    # Create initial admin account if not exists
    if not User.query.filter_by(email='admin@admin.com').first():
        password = os.environ.get('INITIAL_ADMIN_PASSWORD')
        if not password or len(password) < 12:
            raise RuntimeError(
                'Set INITIAL_ADMIN_PASSWORD to a unique password of at least 12 characters '
                'before initializing a new admin account.'
            )
        admin = User(name='Admin', email=os.environ.get('INITIAL_ADMIN_EMAIL', 'admin@admin.com'), role='Admin')
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        print(f'Admin user created: {admin.email}')
    else:
        print('Admin user already exists.')

    print('Database initialization complete.')