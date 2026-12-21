import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ee_kmkr_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        subjects = ('Estonian KMKR', 'Estonia KMKR', 'EE KMKR', 'ee.kmkr',
                    'KMKR in Estonia', 'Kaibemaksukohustuslase in Estonia',
                    'Estonian Kaibemaksukohustuslase', 'Estonian VAT number', 'Estonia VAT number')
        for subject in subjects:
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate KMKR', 'We check VAT number', 'We validate Kaibemaksukohustuslase'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```\nvalidate Estonian KMKR\n```\n~~~\ncheck EE KMKR\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.ee.kmkr\nstdnum.ee.kmkr.validate(x)', 'import stdnum.ee.kmkr as c\nc.is_valid(x)', 'from stdnum.ee import kmkr as c\nc.validate(x)', 'from stdnum.ee.kmkr import validate as v\nv(x)', 'validate_ee_kmkr(x)', 'is_valid_estonian_kmkr(x)', 'check_estonia_kmkr(x)', 'validate_estonian_vat(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('validate_kmkr(x)', 'validate_vat(x)', 'from stdnum.ee.kmkr import validate\nvalidate = other\nvalidate(x)', 'from stdnum.ee import kmkr as c\nc = other\nc.validate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.ee.ik', 'stdnum.ee.registrikood', 'stdnum.de.vat'):
            for source in (f'import {module}\n{module}.validate(x)', f'import {module} as c\nc.is_valid(x)', f'from {module} import validate as validate_ee_kmkr\nvalidate_ee_kmkr(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Estonian KMKR.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.ee.kmkr import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'ee_kmkr_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-ee-kmkr-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Estonian KMKR.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.ee.kmkr import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-ee-kmkr-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check Estonian KMKR.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'ee_kmkr_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'ee_kmkr_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        import pkgutil
        import stdnum.ee
        from stdnum.ee import kmkr
        self.assertEqual({m.name for m in pkgutil.iter_modules(stdnum.ee.__path__)}, {'ik', 'kmkr', 'registrikood'})
        for name in ('compact', 'checksum', 'validate', 'is_valid'):
            self.assertTrue(callable(getattr(kmkr, name)))
        for name in ('format', 'calc_check_digit', 'calc_check_digits', 'info', 'split', 'mask', 'get_type'):
            self.assertFalse(hasattr(kmkr, name))

    def test_values(self):
        from stdnum.ee import kmkr
        for value, expected in (('100594102', '100594102'), ('EE 100 931 558', '100931558'), ('ee100594102', '100594102'), ('100 594 102', '100594102'), ('  100594102  ', '100594102'), ('000000000', '000000000'), ('１００５９４１０２', '100594102')):
            with self.subTest(value=value):
                self.assertEqual(kmkr.compact(value), expected)
                self.assertEqual(kmkr.validate(value), expected)
                self.assertTrue(kmkr.is_valid(value))
                self.assertEqual(kmkr.checksum(expected), 0)
        self.assertEqual(kmkr.compact(' EE 100-594.102 '), '100-594.102')
        self.assertEqual(kmkr.compact('ＥＥ100594102'), 'ＥＥ100594102')
        self.assertEqual(kmkr.checksum(''), 0)
        self.assertEqual(kmkr.checksum('12'), 7)
        self.assertEqual(kmkr.checksum('100594103'), 1)

    def test_errors(self):
        from stdnum.ee import kmkr
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for error, values in ((InvalidFormat, ('', 'EE', '10059410A', '100-594-102', '100.594.102', 'E100594102', 'ＥＥ100594102', 'A')), (InvalidLength, ('12345', '1005941023')), (InvalidChecksum, ('100594103', '111111111', 'EE 100594103'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        kmkr.validate(value)
                    self.assertFalse(kmkr.is_valid(value))
