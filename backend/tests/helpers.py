from app import config, db


def db_of(P):
    return db.session(config.workspaces_dir() / P.rsplit("/", 1)[-1] / "project.sqlite")


def section_id(P, chapter, title):
    with db_of(P) as con:
        return con.execute("SELECT s.id FROM sections s JOIN chapters c ON c.id=s.chapter_id "
                           "WHERE c.number=? AND s.title=?", (chapter, title)).fetchone()[0]


def add_block(P, sid, text, locked=0):
    with db_of(P) as con:
        return con.execute("INSERT INTO blocks(section_id,position,text,locked) VALUES(?,"
                           "(SELECT COUNT(*) FROM blocks WHERE section_id=?),?,?)",
                           (sid, sid, text, locked)).lastrowid
