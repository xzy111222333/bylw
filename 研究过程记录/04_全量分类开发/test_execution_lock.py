import tempfile,unittest
from pathlib import Path
import execution_lock as l
class LockChecks(unittest.TestCase):
    def test_exclusive_and_release(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'label.lock'
            with l.acquire(path) as first:
                self.assertTrue(first)
                with l.acquire(path) as second:self.assertFalse(second)
            with l.acquire(path) as after:self.assertTrue(after)
    def test_different_labels(self):
        with tempfile.TemporaryDirectory() as d:
            with l.acquire(Path(d)/'a.lock') as a,l.acquire(Path(d)/'b.lock') as b:self.assertTrue(a and b)
if __name__=='__main__':unittest.main()
