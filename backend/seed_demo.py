from app.models.db import initialize_db, session_scope
from app.services.demo import seed_demo


if __name__ == "__main__":
    initialize_db()
    with session_scope() as database:
        seed_demo(database)
    print("DEMO DATA seeded.")
