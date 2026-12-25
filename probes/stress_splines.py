"""Проверки сложных профилей. Запуск из корня проекта через Python FreeCAD."""
import FreeCAD
import math
import sys
import unittest
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / "tests")]
from run import V, Part, profile, build, rational_ellipse


class Stress(unittest.TestCase):
    def test_waves(self):
        for cycles in (2, 4, 6):
            with self.subTest(cycles=cycles):
                c = Part.BSplineCurve()
                c.interpolate([V(i * 2, 2 * math.sin(math.pi * i / 8))
                               for i in range(16 * cycles + 1)])
                solid = build(profile([(0, c)]), "Symmetric", 1, 5, False)
                self.assertTrue(solid.isValid())
                self.assertEqual(len(solid.Solids), 1)
                self.assertAlmostEqual(solid.Volume, 5 * c.toShape().Length,
                                       delta=0.002 * 5 * c.toShape().Length)

    def test_stars(self):
        for step in (3, 5, 7, 9):
            with self.subTest(step=step):
                c = Part.BSplineCurve()
                c.interpolate([V(10 * math.cos(i * step * math.pi / 16),
                                 10 * math.sin(i * step * math.pi / 16))
                               for i in range(32)], True)
                with self.assertRaisesRegex(ValueError, "Самопересечение"):
                    profile([(0, c)])

    def test_tight_bends(self):
        for b in (3, 4, 6):
            with self.subTest(b=b):
                p = profile([(0, rational_ellipse(20, b))])
                radius = b ** 2 / 20
                with self.assertRaises(ValueError):
                    build(p, "Inside", 1.2 * radius, 5, False)
                solid = build(p, "Inside", 0.4 * radius, 5, False)
                self.assertTrue(solid.isValid())
                self.assertEqual(len(solid.Solids), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

