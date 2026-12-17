from sqlalchemy import inspect


def upgrade_visualization_schema(engine):
    """Add only this module's nullable columns; retain legacy tasks and files."""
    schema=inspect(engine)
    if schema.has_table('outfit_visualizations'):
        columns={c['name'] for c in schema.get_columns('outfit_visualizations')}
        with engine.begin() as connection:
            for name,kind in {'avatar_reference':'JSON','model_reference':'JSON',
                              'recommendation_version':'VARCHAR(80)','recommendation_snapshot':'JSON',
                              'subject_file_id':'VARCHAR(40)'}.items():
                if name not in columns:
                    connection.exec_driver_sql(f'ALTER TABLE outfit_visualizations ADD COLUMN {name} {kind}')
