from io import BytesIO

import httpx
import numpy as np
import pytest
from PIL import Image

from app.api.routes import disease_detection
from app.auth.dependencies import get_current_user
from app.main import app


@pytest.fixture
def verified_account():
    app.dependency_overrides[get_current_user] = lambda: None
    yield
    app.dependency_overrides.pop(get_current_user)


def upload(raw_image: bytes) -> httpx.Response:
    import asyncio

    async def request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(
                "/api/v1/disease-detection/analyze",
                files={"image": ("leaf.png", raw_image, "image/png")},
            )

    return asyncio.run(request())


def test_crop_image_upload_returns_model_prediction(monkeypatch, verified_account):
    class Model:
        def run(self, outputs, inputs):
            assert outputs == ["logits"]
            assert inputs["input"].shape == (1, 3, 224, 224)
            return [np.array([[0.0, 2.0]], dtype=np.float32)]

    monkeypatch.setattr(
        disease_detection, "load_model", lambda: (Model(), ["Apple___healthy", "Apple___Apple_scab"])
    )
    image = BytesIO()
    Image.new("RGB", (350, 250), "green").save(image, format="PNG")

    response = upload(image.getvalue())

    assert response.status_code == 200
    assert response.json() == {"disease": "Apple — Apple scab", "confidence": "96.7%"}


@pytest.mark.parametrize(
    ("raw_image", "status"),
    [(b"not an image", 422), (b"0" * (disease_detection.MAX_IMAGE_BYTES + 1), 413)],
)
def test_rejects_bad_image_uploads(raw_image, status, verified_account):
    assert upload(raw_image).status_code == status
