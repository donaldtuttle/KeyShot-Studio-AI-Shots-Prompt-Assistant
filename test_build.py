"""Offline packaging tests. No LLM or rendering calls."""
import io, json, unittest, zipfile, hashlib
from build import generate, NAME, SOURCE, FILES

class Distribution(unittest.TestCase):
    def test_repeatability(self):
        self.assertEqual(generate(), generate())

    def test_contents(self):
        output = generate()
        sums = dict(line.split('  ')[::-1] for line in output.pop('SHA256SUMS').decode().splitlines())
        self.assertEqual(set(sums), set(output))
        self.assertEqual(len(output), 3)
        for name, raw in output.items():
            self.assertEqual(hashlib.sha256(raw).hexdigest(), sums[name])
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                prefix = ('' if name.endswith('-skill.zip') else 'skills/') + NAME + '/'
                expected = {prefix+p for p in FILES}
                if name.endswith('-claude-code.zip'):
                    expected.update(['README.md','LICENSE','.claude-plugin/plugin.json'])
                    self.assertEqual(z.read('LICENSE'),z.read(prefix+'LICENSE'))
                if name.endswith('-openai.zip'):
                    expected.add('plugin.json')
                self.assertCountEqual(z.namelist(),expected)
                for p in FILES:
                    self.assertEqual(z.read(prefix+p),(SOURCE/p).read_bytes().replace(b'\r\n',b'\n'))
                for p in expected:
                    if p.endswith('plugin.json'):
                        m=json.loads(z.read(p))
                        self.assertEqual(m['name'],NAME)
                        self.assertIn('-'+m['version']+'-',name)
                        self.assertIn('version: "'+m['version']+'"',z.read(prefix+'SKILL.md').decode())

    def test_instruction_coverage(self):
        body=(SOURCE/'SKILL.md').read_text(encoding='utf8')
        for item in ['FOCUS: PRODUCT','FOCUS: SCENE','Repeat the product','ignores CAD',
                     'Transform','Replace','Upscale','2–4 prose prompts','no prompt',
                     'Never surface an "exclusions" section','ask once','alpha channel']:
            with self.subTest(item=item):
                self.assertIn(item,body)
        self.assertNotIn('Always output both formats',body)
        self.assertIn('Clean Studio',(SOURCE/'references/modes.md').read_text(encoding='utf8'))

if __name__=='__main__':
    unittest.main()
