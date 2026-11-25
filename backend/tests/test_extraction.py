from app.services.extraction import extract_spreadsheet, pack_paragraphs
from app.services.retrieval import content_terms, identifier_terms, looks_like_identifier


def test_csv_with_cp1252_and_semicolons(tmp_path):
    p = tmp_path / "eu.csv"
    p.write_bytes("Name;City;Amount\nJosé;Málaga;1.0\n;;\nZoë;Köln;2\n".encode("cp1252"))
    res = extract_spreadsheet(str(p), "csv")
    assert [u.row_data["Name"] for u in res.units] == ["José", "Zoë"]
    assert res.units[0].row_data["Amount"] == "1"  # "1.0" cleaned
    assert res.units[0].sheet_name == "Sheet1"


def test_blank_and_duplicate_headers_are_named(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("Name,,Name\nA,1,B\n")
    cols = extract_spreadsheet(str(p), "csv").metadata["sheets"]["Sheet1"]["columns"]
    # pandas already de-duplicates repeated headers as "Name.1"
    assert cols == ["Name", "Column 2", "Name.1"]


def test_pack_paragraphs_respects_target_size():
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 60 for i in range(10))
    passages = pack_paragraphs(text, target=900, minimum=200)
    assert len(passages) > 1
    assert all(len(p) <= 1400 for p in passages)
    assert "Paragraph 0." in passages[0] and "Paragraph 9." in passages[-1]


def test_query_term_parsing():
    assert content_terms("What is the phone number of Ravi Kumar?") == ["phone", "number", "ravi", "kumar"]
    assert identifier_terms("find E1023 or ravi@corp.com") == ["E1023", "ravi@corp.com"]
    assert "98450 12345" in identifier_terms("who has 98450 12345")
    assert looks_like_identifier("CUST-4521")
    assert not looks_like_identifier("Ravi Kumar")
