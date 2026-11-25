import json

from tests.conftest import EMPLOYEES_CSV, POLICY_TEXT, make_pdf

API = "/api/v1"


def ask(client, headers, message, session_id=None, **extra):
    r = client.post(f"{API}/chat/messages", headers=headers, json={"message": message, "session_id": session_id, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_exact_identifier_lookup_cites_the_right_row(client, admin, upload):
    upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    res = ask(client, admin, "Who is E1004?")
    sources = res["message"]["sources"]
    assert sources[0]["row_data"]["Name"] == "Priya Nair"
    assert "exact" in sources[0]["match_type"]
    assert res["message"]["answer_mode"] == "rag"


def test_name_query_ranks_the_named_person_first(client, admin, upload):
    upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    res = ask(client, admin, "Show details of Ravi Kumar")
    assert res["message"]["sources"][0]["row_data"]["Employee ID"] == "E1001"


def test_pronoun_follow_up_uses_previous_subject(client, admin, upload):
    upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    first = ask(client, admin, "Show details of Anita Sharma")
    second = ask(client, admin, "What is her phone number?", session_id=first["session_id"])
    assert second["message"]["sources"][0]["row_data"]["Name"] == "Anita Sharma"
    assert "98861 22334" in second["message"]["content"]


def test_unrelated_question_returns_no_match_without_sources(client, admin, upload):
    upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    res = ask(client, admin, "What is the capital of Australia?")
    assert res["message"]["answer_mode"] == "no_match"
    assert res["message"]["sources"] == []
    assert "couldn't find" in res["message"]["content"]


def test_aggregate_question_is_computed_not_guessed(client, admin, upload):
    upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    res = ask(client, admin, "What is the average salary in Engineering?")
    msg = res["message"]
    assert msg["answer_mode"] == "table"
    # (95000 + 105000 + 88000) / 3
    assert "96,000" in msg["content"]
    assert msg["sources"][0]["kind"] == "computed"
    assert "3 of 6 rows" in msg["sources"][0]["source_location"]


def test_count_by_group(client, admin, upload):
    upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    msg = ask(client, admin, "How many employees per department?")["message"]
    assert msg["answer_mode"] == "table"
    assert "| Engineering | 3 |" in msg["content"]
    assert "| Sales | 2 |" in msg["content"]


def test_phone_number_of_is_a_lookup_not_a_count(client, admin, upload):
    # regression: "number of" in "phone number of" used to trigger a row count
    upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    msg = ask(client, admin, "What is the phone number of Arjun Rao?")["message"]
    assert msg["answer_mode"] == "rag"
    assert "91234 56789" in msg["content"]


def test_unrelated_how_many_question_is_not_counted_against_a_sheet(client, admin, upload):
    # regression: "how many days of leave" was answered with the employee sheet's row count
    upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    upload(admin, "handbook.pdf", make_pdf(POLICY_TEXT))
    msg = ask(client, admin, "How many days of annual leave do employees get?")["message"]
    assert msg["answer_mode"] == "rag"
    assert msg["sources"][0]["source_location"] == "Page 1"


def test_only_cited_sources_are_kept():
    from app.services.chat_pipeline import cited_sources

    sources = [{"index": i} for i in (1, 2, 3)]
    assert [s["index"] for s in cited_sources("Phone is 123 [2].", sources)] == [2]
    assert len(cited_sources("no citations here", sources)) == 3


def test_pdf_passage_retrieval(client, admin, upload):
    upload(admin, "handbook.pdf", make_pdf(POLICY_TEXT))
    msg = ask(client, admin, "How many days of annual leave do employees get?")["message"]
    # no spreadsheet => falls through to retrieval
    assert msg["answer_mode"] == "rag"
    assert msg["sources"][0]["source_location"] == "Page 1"


def test_users_cannot_retrieve_each_others_private_data(client, make_user, upload):
    alice = make_user("alice@example.com")
    bob = make_user("bob@example.com")
    upload(alice, "salaries.csv", EMPLOYEES_CSV.encode())
    res = ask(client, bob, "What is Ravi Kumar's salary?")
    assert res["message"]["sources"] == []
    assert "95000" not in res["message"]["content"]
    search = client.post(f"{API}/search", headers=bob, json={"query": "Ravi Kumar"}).json()
    assert search["total_found"] == 0


def test_document_scope_restricts_retrieval(client, admin, upload):
    emp = upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    pdf = upload(admin, "handbook.pdf", make_pdf(POLICY_TEXT))
    res = ask(client, admin, "remote work policy", document_ids=[emp["id"]])
    assert all(s["document_id"] == emp["id"] for s in res["message"]["sources"])
    res = ask(client, admin, "remote work policy", document_ids=[pdf["id"]])
    assert res["message"]["sources"][0]["document_id"] == pdf["id"]


def test_history_keeps_order_and_sources(client, admin, upload):
    upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    first = ask(client, admin, "Show details of John Mathew")
    sid = first["session_id"]
    detail = client.get(f"{API}/chat/sessions/{sid}", headers=admin).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][1]["sources"][0]["row_data"]["Name"] == "John Mathew"


def test_streaming_endpoint_emits_meta_tokens_done(client, admin, upload):
    upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    with client.stream("POST", f"{API}/chat/messages/stream", headers=admin, json={"message": "Who is E1002?"}) as r:
        assert r.status_code == 200
        body = "".join(r.iter_text())
    events = [blk for blk in body.split("\n\n") if blk.strip()]
    names = [e.split("\n")[0].removeprefix("event: ") for e in events]
    assert names[0] == "meta" and names[-1] == "done" and "token" in names
    done = json.loads(events[-1].split("data: ", 1)[1])
    assert done["message"]["sources"][0]["row_data"]["Name"] == "Anita Sharma"


def test_feedback_rename_export_delete(client, admin, upload):
    upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    res = ask(client, admin, "Show details of Meera Iyer")
    sid, mid = res["session_id"], res["message"]["id"]

    assert client.post(f"{API}/chat/messages/{mid}/feedback", headers=admin, json={"value": 1}).json()["feedback"] == 1
    assert client.patch(f"{API}/chat/sessions/{sid}", headers=admin, json={"title": "Meera"}).json()["title"] == "Meera"

    export = client.get(f"{API}/chat/sessions/{sid}/export", headers=admin)
    assert export.headers["content-type"].startswith("text/markdown")
    assert "## Q: Show details of Meera Iyer" in export.text
    assert "employees.csv" in export.text

    stats = client.get(f"{API}/admin/stats", headers=admin).json()
    assert stats["questions_total"] == 1 and stats["feedback_up"] == 1
    assert stats["top_documents"][0]["filename"] == "employees.csv"

    assert client.delete(f"{API}/chat/sessions/{sid}", headers=admin).status_code == 204
    assert client.get(f"{API}/chat/sessions/{sid}", headers=admin).status_code == 404


def test_cannot_post_into_someone_elses_conversation(client, admin, make_user, upload):
    upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    sid = ask(client, admin, "Show details of Ravi Kumar")["session_id"]
    other = make_user()
    r = client.post(f"{API}/chat/messages", headers=other, json={"message": "and his phone?", "session_id": sid})
    assert r.status_code == 404
