from app import create_app


def test_upload_report_with_space_in_name(tmp_path):
    client = create_app(tmp_path / "files").test_client()
    assert client.put("/files/Q3 report.csv", data=b"a,b\n1,2\n").status_code == 201
    assert client.get("/files/Q3 report.csv").data == b"a,b\n1,2\n"
