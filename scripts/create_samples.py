from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.documents import generate

root = Path(__file__).resolve().parents[1] / "samples"
templates, outputs = root / "templates", root / "generated"
templates.mkdir(parents=True, exist_ok=True); outputs.mkdir(parents=True, exist_ok=True)
content = "Executive summary\nRevenue increased 12 percent year over year.\n\nKey priorities\nImprove customer onboarding and reduce support response time."
for ext in ("docx", "pptx", "xlsx"):
    data, _ = generate("Quarterly Business Review", content, ext)
    (templates / f"quarterly-review-template.{ext}").write_bytes(data)
    (outputs / f"quarterly-review-sample.{ext}").write_bytes(data)
print(f"Created three sample templates and three generated outputs in {root}")
