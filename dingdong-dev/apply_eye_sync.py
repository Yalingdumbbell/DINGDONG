"""Set the requested eye addresses while retaining all existing scene overrides."""
import json
import os
from pathlib import Path
import tempfile


def configure(root):
    path = Path(root) / "eye_config.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if not isinstance(data, dict):
        raise ValueError("eye_config.json must contain an object")
    data["devices"] = ["http://10.47.81.173", "http://10.47.81.52"]
    fd, temporary = tempfile.mkstemp(prefix=".eyes-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump(data, output, ensure_ascii=False, indent=2)
            output.write("\n")
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return path


if __name__ == "__main__":
    print("双眼地址已配置", configure(Path(__file__).resolve().parent))
