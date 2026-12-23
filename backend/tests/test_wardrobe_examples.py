import pytest
from sqlalchemy import text

from app.modules.wardrobe.ai import DevelopmentMockRecognizer, recognition_from_dict
from app.modules.wardrobe.models import Item, UploadedFile


def test_recognition_labels_are_readable_for_cached_and_new_suggestions():
    row = recognition_from_dict({"color": "Cream", "material": "knit", "pattern": "cable"})
    assert (row.color, row.material, row.pattern) == ("米白色", "针织", "麻花纹")
    assert recognition_from_dict(row.to_dict()) == row


@pytest.mark.parametrize("kind,route,email", [
    ("single", "", "demo@yida.com"),
    ("batch", "/batch", "test@test.com"),
])
def test_warm_examples_match_real_uploads(kind, route, email, client, db_session, settings, auth, monkeypatch):
    db_session.execute(text("CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, email TEXT)"))
    db_session.execute(text("INSERT INTO users(id, email) VALUES ('user_a', :email)"), {"email": email})
    db_session.commit()
    path = f"/api/v1/wardrobe/examples/{kind}"
    assert client.post(path + "/prepare").status_code == 401
    assert client.post(path + "/prepare", headers=auth("user_b")).status_code == 403
    settings.wardrobe_ai_provider = "openai_compatible"
    settings.wardrobe_ai_model = "qwen3.5:4b"
    settings.wardrobe_ai_base_url = "https://example.com/v1"
    assert client.post(path + "/prepare", headers=auth()).status_code == 409
    settings.wardrobe_ai_base_url = "http://127.0.0.1:11434/v1"
    settings.wardrobe_ai_api_key = "ollama"
    calls = []

    class Model(DevelopmentMockRecognizer):
        model = settings.wardrobe_ai_model

        def recognize(self, image_path):
            calls.append("single")
            return super().recognize(image_path)

        def recognize_batch(self, image_path):
            calls.append("batch")
            return super().recognize_batch(image_path)

    monkeypatch.setattr("app.modules.wardrobe.smart.get_recognizer", lambda _: Model())
    for _ in range(2):
        response = client.post(path + "/prepare", headers=auth())
        assert response.status_code == 200, response.text
    assert not db_session.query(Item).count()
    assert not db_session.query(UploadedFile).count()
    photo = client.get(path)
    assert photo.headers["content-type"] == "image/jpeg"
    upload = client.post("/api/v1/uploads/image", files={"file": ("demo.jpg", photo.content, "image/jpeg")},
                         headers=auth()).json()["data"]
    response = client.post("/api/v1/ai/recognize" + route, headers=auth(),
                           json={"imageFileId": upload["fileId"]})
    assert response.status_code in (200, 201), response.text
    assert calls == [kind]
