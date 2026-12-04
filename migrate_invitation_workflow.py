"""Add invitation scoring, delivery retry, and event status columns additively.

Run once against the configured application database:
    venv\\Scripts\\python.exe migrate_invitation_workflow.py
"""
from sqlalchemy import inspect, text

from app import app, db


ADDITIONS = {
    'events': {
        'volunteers_filled_at': 'DATETIME NULL',
        'filled_notification_sent_at': 'DATETIME NULL',
        'backup_notification_sent_at': 'DATETIME NULL',
    },
    'event_invitations': {
        'match_score': 'FLOAT NULL',
        'score_breakdown': 'TEXT NULL',
        'sent_at': 'DATETIME NULL',
        'dispatch_started_at': 'DATETIME NULL',
        'delivery_attempts': 'INTEGER NOT NULL DEFAULT 0',
        'next_attempt_at': 'DATETIME NULL',
        'last_delivery_error': 'VARCHAR(200) NULL',
        'token_nonce': 'VARCHAR(64) NULL',
    },
}


with app.app_context():
    db.create_all()
    with db.engine.begin() as connection:
        inspector = inspect(connection)
        existing_tables = set(inspector.get_table_names())
        for table_name, columns in ADDITIONS.items():
            if table_name not in existing_tables:
                raise RuntimeError(f'Required table is missing: {table_name}')
            existing_columns = {
                column['name'] for column in inspector.get_columns(table_name)
            }
            for column_name, column_type in columns.items():
                if column_name in existing_columns:
                    print(f'{table_name}.{column_name} already exists; skipped.')
                    continue
                connection.execute(text(
                    f'ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}'
                ))
                print(f'Added {table_name}.{column_name}.')
                existing_columns.add(column_name)

print('Invitation workflow schema is ready. No existing records were deleted.')
