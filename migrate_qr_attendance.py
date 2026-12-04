"""Add secure volunteer QR tokens and attendance audit records additively.

Run once against the configured application database:
    venv\\Scripts\\python.exe migrate_qr_attendance.py
"""
from sqlalchemy import inspect, text

from app import app, db


with app.app_context():
    # Creates only missing tables; existing attendance, assignments, and users remain intact.
    db.create_all()
    with db.engine.begin() as connection:
        inspector = inspect(connection)
        if 'event_qr_tokens' not in inspector.get_table_names():
            raise RuntimeError('Required table is missing: event_qr_tokens')
        columns = {
            column['name']
            for column in inspector.get_columns('event_qr_tokens')
        }
        if 'revoked_at' not in columns:
            connection.execute(text(
                'ALTER TABLE event_qr_tokens ADD COLUMN revoked_at DATETIME NULL'
            ))
            print('Added event_qr_tokens.revoked_at.')
        else:
            print('event_qr_tokens.revoked_at already exists; skipped.')

        for table_name in ('volunteer_qr_tokens', 'attendance_audit'):
            if table_name not in inspect(connection).get_table_names():
                raise RuntimeError(f'Required table was not created: {table_name}')

print('QR attendance schema is ready. No existing records were deleted.')
