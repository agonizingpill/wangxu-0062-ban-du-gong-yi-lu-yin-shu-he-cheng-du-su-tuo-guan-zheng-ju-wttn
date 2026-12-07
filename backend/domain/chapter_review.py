"""Apply a robust rate model to record evidence, without editing the master."""
from core.errors import DomainError
from core.jobs import enqueue
from domain import edition_catalog as cat,original_windows,reference_takes,robust_ar


def queue(conn,chapter):
    code=chapter["code"]
    if len(original_windows.records(conn,code))<6:
        raise DomainError(409,"Record six contiguous master windows before screening")
    refs=reference_takes.observations(conn,chapter["edition"])
    if len(refs)<2 or sum(len(item["rate_words_sec"])-2 for item in refs)<20:
        raise DomainError(409,"The edition does not have enough independent timing reference windows")
    conn.execute("UPDATE source_chapters SET phase='queued' WHERE code=%s",(code,))
    return enqueue(conn,"screen_audio_timing",{"code":code})


def execute(conn,code):
    row=cat.chapter(conn,code,phase="queued",lock=True)
    refs=reference_takes.observations(conn,row["edition"])
    model,limit,rows,digest=robust_ar.fit(refs)
    conn.execute(
        "INSERT INTO chapter_rate_reviews(chapter,ar_coefficients,threshold,reference_rows,training_digest) "
        "VALUES (%s,%s,%s,%s,%s)",(code,model.coef_.tolist(),limit,rows,digest),
    )
    rates=[r["word_count"]*1000/(r["source_to_ms"]-r["source_from_ms"]) for r in original_windows.records(conn,code)]
    for data in robust_ar.inspect(model,rates,limit):
        conn.execute(
            "INSERT INTO timing_findings(chapter,seq,expected_wps,observed_wps,residual_wps,anomaly) "
            "VALUES (%s,%s,%s,%s,%s,%s)",(code,*data),
        )
    conn.execute("UPDATE source_chapters SET phase='reviewed' WHERE code=%s",(code,))
    return evidence(conn,code)


def evidence(conn,code):
    model=conn.execute("SELECT * FROM chapter_rate_reviews WHERE chapter=%s",(code,)).fetchone()
    findings=conn.execute("SELECT * FROM timing_findings WHERE chapter=%s ORDER BY seq",(code,)).fetchall()
    return {"model":model,"findings":findings}
