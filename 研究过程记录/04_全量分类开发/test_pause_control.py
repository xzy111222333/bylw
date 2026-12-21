import tempfile,unittest
from pathlib import Path
import pipeline as p

class PauseControlTests(unittest.TestCase):
    def test_empty_root_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertFalse(p.model_has_pause('Grok',Path(folder)))
    def test_new_marker_visible_between_batches(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            self.assertFalse(p.model_has_pause('Grok',root))
            task=root/'试运行_v0.2'/'Grok_P03_hash'
            task.mkdir(parents=True)
            (task/'usage_alert.json').write_text('{}',encoding='utf-8')
            self.assertTrue(p.model_has_pause('Grok',root))
            self.assertFalse(p.model_has_pause('GPT',root))
    def test_prior_version_authentication_pause(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            task=root/'试运行_v0.1'/'Claude_P01_hash'
            task.mkdir(parents=True)
            (task/'authentication_alert.json').write_text('{}',encoding='utf-8')
            self.assertTrue(p.model_has_pause('Claude',root))

if __name__=='__main__':unittest.main()
