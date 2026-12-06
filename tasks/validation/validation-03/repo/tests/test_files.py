from app import create_app


def test_upload_file_with_space_in_name(tmp_path):
    client = create_app(tmp_path / "files").test_client()
    assert client.put("/files/invoice march.pdf", data=b'%PDF-1.4 test').status_code == 201
    assert client.get("/files/invoice march.pdf").data == b'%PDF-1.4 test'
