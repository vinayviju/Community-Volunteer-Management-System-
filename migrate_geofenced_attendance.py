"""Add event geofence and event-QR attendance state columns additively.

Run once against the configured application database:
    venv\\Scripts\\python.exe migrate_geofenced_attendance.py
"""
from sqlalchemy import inspect, text

from app import app, db


def migrate_schema(connection):
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    required_tables = {'events', 'attendance'}
    missing_tables = required_tables - tables
    if missing_tables:
        raise RuntimeError(
            'Required table(s) are missing: ' + ', '.join(sorted(missing_tables))
        )

    additions = {
        'events': {
            'gps_latitude': 'NUMERIC(10, 7) NULL',
            'gps_longitude': 'NUMERIC(10, 7) NULL',
            'attendance_radius_m': 'INTEGER NULL',
        },
        'attendance': {
            'check_in_at': 'DATETIME NULL',
            'check_out_at': 'DATETIME NULL',
        },
    }

    for table_name, columns_to_add in additions.items():
        existing_columns = {
            column['name']
            for column in inspect(connection).get_columns(table_name)
        }
        for column_name, column_type in columns_to_add.items():
            if column_name in existing_columns:
                print(f'{table_name}.{column_name} already exists; skipped.')
                continue
            connection.execute(text(
                f'ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}'
            ))
            print(f'Added {table_name}.{column_name}.')


if __name__ == '__main__':
    with app.app_context():
        with db.engine.begin() as connection:
            migrate_schema(connection)

    print('Geofenced attendance schema is ready. Existing records were retained.')
