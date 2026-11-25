import io

from tests.conftest import EMPLOYEES_CSV, POLICY_TEXT, make_pdf

API = "/api/v1"


def test_csv_upload_is_processed_into_rows(client, admin, upload):
    doc = upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    assert doc["status"] == "completed", doc
    assert doc["chunk_count"] == 6
    assert doc["doc_metadata"]["sheets"]["Sheet1"]["columns"][:3] == ["Employee ID", "Name", "Department"]

    preview = client.get(f"{API}/documents/{doc['id']}/preview?limit=2", headers=admin).json()
    assert preview["total"] == 6
    assert preview["chunks"][0]["row_data"]["Name"] == "Ravi Kumar"
    assert preview["chunks"][0]["source_location"] == "row 2"


def test_pdf_upload_is_split_by_page(client, admin, upload):
    doc = upload(admin, "policy.pdf", make_pdf(POLICY_TEXT))
    assert doc["status"] == "completed", doc
    assert doc["doc_metadata"]["page_count"] == 2
    preview = client.get(f"{API}/documents/{doc['id']}/preview", headers=admin).json()
    assert {c["source_location"] for c in preview["chunks"]} == {"Page 1", "Page 2"}


def test_renamed_binary_is_rejected(client, admin):
    r = client.post(
        f"{API}/documents/upload",
        headers=admin,
        files=[("files", ("report.pdf", io.BytesIO(b"MZ\x90\x00 definitely an exe"), "application/pdf"))],
    )
    assert r.status_code == 201
    body = r.json()
    assert body["uploaded"] == []
    assert "doesn't look like" in body["rejected"][0]["reason"]


def test_unsupported_extension_and_good_file_in_same_batch(client, admin):
    r = client.post(
        f"{API}/documents/upload",
        headers=admin,
        files=[
            ("files", ("notes.docx", io.BytesIO(b"PK\x03\x04..."), "application/octet-stream")),
            ("files", ("people.csv", io.BytesIO(EMPLOYEES_CSV.encode()), "text/csv")),
        ],
    )
    body = r.json()
    assert [d["filename"] for d in body["uploaded"]] == ["people.csv"]
    assert body["rejected"][0]["filename"] == "notes.docx"


def test_path_traversal_filename_is_neutralised(client, admin):
    r = client.post(
        f"{API}/documents/upload",
        headers=admin,
        files=[("files", ("../../etc/evil.csv", io.BytesIO(EMPLOYEES_CSV.encode()), "text/csv"))],
    )
    assert r.json()["uploaded"][0]["filename"] == "evil.csv"


def test_private_documents_are_invisible_to_other_users(client, make_user, upload):
    alice = make_user("alice@example.com")
    bob = make_user("bob@example.com")
    doc = upload(alice, "alice.csv", EMPLOYEES_CSV.encode())

    assert client.get(f"{API}/documents", headers=bob).json()["total"] == 0
    assert client.get(f"{API}/documents/{doc['id']}", headers=bob).status_code == 404
    assert client.delete(f"{API}/documents/{doc['id']}", headers=bob).status_code == 404


def test_shared_document_is_readable_but_not_deletable_by_others(client, make_user, upload):
    alice = make_user("alice@example.com")
    bob = make_user("bob@example.com")
    doc = upload(alice, "team.csv", EMPLOYEES_CSV.encode())
    r = client.patch(f"{API}/documents/{doc['id']}", headers=alice, json={"visibility": "shared"})
    assert r.json()["visibility"] == "shared"

    listing = client.get(f"{API}/documents", headers=bob).json()
    assert [d["filename"] for d in listing["documents"]] == ["team.csv"]
    assert listing["documents"][0]["is_owner"] is False
    assert client.delete(f"{API}/documents/{doc['id']}", headers=bob).status_code == 403


def test_reprocess_and_delete(client, admin, upload):
    doc = upload(admin, "employees.csv", EMPLOYEES_CSV.encode())
    r = client.post(f"{API}/documents/{doc['id']}/reprocess", headers=admin)
    assert r.status_code == 202
    assert client.get(f"{API}/documents/{doc['id']}", headers=admin).json()["status"] == "completed"
    assert client.delete(f"{API}/documents/{doc['id']}", headers=admin).status_code == 204
    assert client.get(f"{API}/documents/{doc['id']}", headers=admin).status_code == 404


def test_scanned_pdf_gets_a_clear_error(client, admin, upload):
    import fitz

    pdf = fitz.open()
    pdf.new_page()  # no text at all
    doc = upload(admin, "scan.pdf", pdf.tobytes())
    assert doc["status"] == "failed"
    assert "scanned" in doc["error_message"]
