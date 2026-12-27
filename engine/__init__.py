import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LITE = os.getenv('THREATLENS_LITE')=='1'
sys.path.insert(0, str(ROOT / '.packages'))
os.environ.setdefault('YOLO_OFFLINE', 'true')
os.environ.setdefault('YOLO_AUTOINSTALL', 'false')
DATA = Path(os.environ.get('THREATLENS_STORAGE', ROOT / 'storage')).resolve()
