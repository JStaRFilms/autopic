"""Download official model files, verifying bytes before installation."""

from pathlib import Path
from urllib.request import urlopen
from hashlib import sha256

HOST = "https://storage.googleapis.com/mediapipe-models/"
MODELS = {
    "face.onnx": (
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    "face_landmarker.task": (
        HOST + "face_landmarker/face_landmarker/float16/1/face_landmarker.task",
        "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
    ),
    "body_skin.tflite": (
        HOST
        + "image_segmenter/selfie_multiclass_256x256/float32/1/selfie_multiclass_256x256.tflite",
        "c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0",
    ),
}
if __name__ == "__main__":
    for name, (url, checksum) in MODELS.items():
        path = Path(__file__).with_name(name)
        if path.exists() and sha256(path.read_bytes()).hexdigest() == checksum:
            continue
        print("Fetching", name)
        with urlopen(url, timeout=90) as response:
            data = response.read()
        if sha256(data).hexdigest() != checksum:
            raise RuntimeError("Checksum mismatch: " + name)
        path.write_bytes(data)
