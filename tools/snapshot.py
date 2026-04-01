import os
import shutil
import datetime

class SnapshotManager:
    def __init__(self, project_dir: str, snapshots_dir: str):
        self.project_dir   = project_dir
        self.snapshots_dir = snapshots_dir
        os.makedirs(snapshots_dir, exist_ok=True)

    def take(self, label: str = "") -> str:
        ts   = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        name = f"{ts}_{label}" if label else ts
        dest = os.path.join(self.snapshots_dir, name)
        if os.path.exists(self.project_dir):
            shutil.copytree(self.project_dir, dest)
        else:
            os.makedirs(dest)
        return name

    def restore(self, snapshot_name: str) -> bool:
        src = os.path.join(self.snapshots_dir, snapshot_name)
        if not os.path.exists(src):
            return False
        if os.path.exists(self.project_dir):
            shutil.rmtree(self.project_dir)
        shutil.copytree(src, self.project_dir)
        return True

    def list_snapshots(self) -> list:
        if not os.path.exists(self.snapshots_dir):
            return []
        return sorted(os.listdir(self.snapshots_dir))
