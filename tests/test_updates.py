from pathlib import Path
import sys, tempfile, unittest, hashlib
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"wake"))
import updates as u


class TestUpdates(unittest.TestCase):
    def test_versions(self):
        self.assertGreater(u.version("v1.10.0"),u.version("1.9.0"))
        with self.assertRaises(ValueError):
            u.version("../main")

    def test_integrity(self):
        u.verify(b"ok","sha256:"+hashlib.sha256(b"ok").hexdigest())
        with self.assertRaises(ValueError):
            u.verify(b"broken","sha256:"+hashlib.sha256(b"ok").hexdigest())

    def test_private_path(self):
        buf = u.io.BytesIO()
        with u.zipfile.ZipFile(buf,"w") as archive:
            archive.writestr(".runtime/display-name.txt","new")
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(ValueError):
            u.prepare(buf.getvalue(),Path(folder))

    def test_update(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            (root/"old").write_text("original")
            (root/"data").write_text("saved")
            (root/"new").write_text("replacement")
            with self.assertRaises(OSError):
                u.apply(root,{"old":root/"new","bad":root/"missing"},root/"backup")
            self.assertEqual((root/"old").read_text(),"original")
            (root/"new").write_text("updated")
            u.apply(root,{"old":root/"new"},root/"another")
            self.assertEqual((root/"old").read_text(),"updated")
            self.assertEqual((root/"data").read_text(),"saved")


if __name__=="__main__":
    unittest.main()
