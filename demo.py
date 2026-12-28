"""上传验证用的小实验：生成彩色图和灰度图，不需要额外图片。"""

from pathlib import Path

import cv2
import numpy as np


def main():
    image = np.full((240, 360, 3), 245, dtype=np.uint8)
    cv2.rectangle(image, (60, 40), (300, 160), (255, 120, 0), -1)
    cv2.circle(image, (180, 100), 45, (0, 200, 100), -1)
    cv2.putText(image, "OpenCV + NumPy", (40, 210),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (30, 30, 30), 2)

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    result = np.hstack((image, cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)))

    output_path = Path(__file__).resolve().parent / "data" / "demo_result.png"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    success, encoded = cv2.imencode(".png", result)
    if not success:
        raise RuntimeError("Image encoding failed.")
    encoded.tofile(output_path)  # 支持包含中文的文件路径。
    print("Demo OK: left = color, right = grayscale.")
    print(f"Image saved to: {output_path}")


if __name__ == "__main__":
    main()
