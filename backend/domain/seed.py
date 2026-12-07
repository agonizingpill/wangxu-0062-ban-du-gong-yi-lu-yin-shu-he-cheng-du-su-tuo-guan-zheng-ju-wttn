"""Synthetic approved rate histories from the public reading edition."""
def seed(conn):
    conn.execute(
        "INSERT INTO reading_editions(code,title,voice_style) VALUES ('BOOK-A08','Pebblebridge stories','calm narrator') "
        "ON CONFLICT DO NOTHING"
    )
    conn.execute("INSERT INTO source_chapters(code,edition,chapter_no) VALUES ('CHAPTER-F1','BOOK-A08',1) "
                 "ON CONFLICT DO NOTHING")
    for track in range(5):
        series=[round(2.52+((i*3+track*7)%13-6)*.023+((i*track)%5-2)*.018,4) for i in range(18)]
        conn.execute(
            "INSERT INTO audited_reference_takes(code,edition,rate_words_sec) VALUES (%s,'BOOK-A08',%s) "
            "ON CONFLICT DO NOTHING",(f"NARRATION-REF-{track+1:02}",series),
        )
