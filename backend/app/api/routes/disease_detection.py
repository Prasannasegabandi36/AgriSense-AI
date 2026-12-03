import hashlib
import json
import logging
from functools import lru_cache
from io import BytesIO
from threading import Lock
from urllib.request import urlopen

import numpy as np
import onnxruntime as ort
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from app.auth.dependencies import get_current_user

router = APIRouter(prefix="/disease-detection", tags=["disease detection"])
logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_IMAGE_PIXELS = 24_000_000
MAX_MODEL_BYTES = 32 * 1024 * 1024
MODEL_URL = (
    "https://huggingface.co/AbhiCommits/cropguard-models/resolve/"
    "17391b07526abeaea4de7d7287c1e083443acc91/"
)
MODEL_SHA256 = "60ba2c9549027ffc3eec19d86691fcce12664e4ee54a7429e8b6caf9489fd2cd"
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
model_lock = Lock()


@lru_cache(maxsize=1)
def load_model() -> tuple[ort.InferenceSession, list[str]]:
    with urlopen(MODEL_URL + "classes.json", timeout=10) as response:
        labels = json.loads(response.read(16_384))
    with urlopen(MODEL_URL + "cropguard.static-int8.onnx", timeout=30) as response:
        weights = response.read(MAX_MODEL_BYTES + 1)
    if len(weights) > MAX_MODEL_BYTES:
        raise ValueError("Disease model exceeds its size limit.")
    if hashlib.sha256(weights).hexdigest() != MODEL_SHA256:
        raise ValueError("Disease model checksum does not match.")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    session = ort.InferenceSession(weights, options, providers=["CPUExecutionProvider"])
    return session, labels


@router.post("/analyze", dependencies=[Depends(get_current_user)])
def analyze_image(image: UploadFile) -> dict[str, str]:
    raw_image = image.file.read(MAX_IMAGE_BYTES + 1)
    if len(raw_image) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image must be 4 MB or smaller.")
    try:
        with Image.open(BytesIO(raw_image), formats=["JPEG", "PNG", "WEBP"]) as source:
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise HTTPException(413, "Image must be 24 megapixels or smaller.")
            rgb = ImageOps.exif_transpose(source).convert("RGB")
            width, height = rgb.size
            scale = 256 / min(width, height)
            left = (width - 224 / scale) / 2
            top = (height - 224 / scale) / 2
            crop = rgb.resize(
                (224, 224),
                Image.Resampling.BILINEAR,
                box=(left, top, width - left, height - top),
            )
    except Image.DecompressionBombError:
        raise HTTPException(413, "Image must be 24 megapixels or smaller.") from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise HTTPException(422, "Choose a valid JPG, PNG, or WEBP image.") from None

    pixels = np.asarray(crop, dtype=np.float32) / 255
    batch = np.ascontiguousarray(((pixels - MEAN) / STD).transpose(2, 0, 1)[None, ...])
    try:
        with model_lock:
            session, labels = load_model()
        logits = session.run(["logits"], {"input": batch})[0][0]
        probabilities = np.exp((logits - logits.max()) / 0.591)
        index = int(probabilities.argmax())
        crop_name, condition = labels[index].split("___", 1)
        confidence = float(probabilities[index] / probabilities.sum())
    except Exception:
        logger.exception("Crop disease inference failed")
        raise HTTPException(503, "Disease analysis is temporarily unavailable. Try again shortly.") from None

    label = f"{crop_name} — {condition.strip('_')}".replace("_", " ")
    return {"disease": label, "confidence": f"{confidence:.1%}"}
