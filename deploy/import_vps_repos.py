from kansovcs.core import db, import_git

conn = db.connect()
u = db.query_one(conn, "SELECT user_id FROM repo_users WHERE username = %s", ("SeanC",))
uid = u["user_id"]

for name, src, br, desc in [
    ("KansoOS", "/tmp/imp-kanso", "main", "KansoOS - kernel, kits, drivers, and desktop userland"),
    ("Kanso-App-Store", "/tmp/imp-ports", "master", "Kanso App Store - app sources, packaging tools and the SDK"),
]:
    if not db.query_one(conn, "SELECT 1 FROM repo_repositories WHERE name = %s", (name,)):
        res = import_git.import_git_repo(
            conn,
            git_source=src,
            repo_name=name,
            user_id=uid,
            objects_dir="/opt/kansovcs/objects",
            branch=br,
        )
        print("Imported:", res)
    else:
        print("Already exists:", name)
    db.execute(
        conn,
        "UPDATE repo_repositories SET visibility = %s, description = %s WHERE name = %s",
        ("public", desc, name),
    )

conn.close()
