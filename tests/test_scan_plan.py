
import unittest
from unittest.mock import patch

from gui.scan_plan import build_scan_plan


class TestScanPlan(unittest.TestCase):

    def test_linear_scan(self):
        dimensions = {
            "dim0": {
                "steps": "10",
                "variables": {
                    "BlinkTime": {
                        "mode": "linear",
                        "min": "100",
                        "max": "1000",
                    }
                },
            }
        }

        plan = build_scan_plan(dimensions)

        self.assertEqual(len(plan), 10)
        self.assertEqual(
            [point["BlinkTime"] for point in plan],
            list(range(100, 1001, 100)),
        )

    def test_multiple_dimensions(self):
        dimensions = {
            "dim0": {
                "steps": "2",
                "variables": {
                    "Frequency": {
                        "mode": "linear",
                        "min": "90",
                        "max": "100",
                    }
                },
            },
            "dim1": {
                "steps": "2",
                "variables": {
                    "Amplitude": {
                        "mode": "data list",
                        "datalist": [0.3, 0.5],
                    }
                },
            },
        }

        plan = build_scan_plan(dimensions)

        self.assertEqual(plan, [
            {"Frequency": 90.0, "Amplitude": 0.3},
            {"Frequency": 90.0, "Amplitude": 0.5},
            {"Frequency": 100.0, "Amplitude": 0.3},
            {"Frequency": 100.0, "Amplitude": 0.5},
        ])

    def test_invalid_data_list(self):
        dimensions = {
            "dim0": {
                "steps": "3",
                "variables": {
                    "BlinkTime": {
                        "mode": "data list",
                        "datalist": [100, 200],
                    }
                },
            }
        }

        with self.assertRaises(ValueError):
            build_scan_plan(dimensions)

    def test_paired_columns_and_cartesian_product(self):
        plan = build_scan_plan({
            "dim0": {"steps": 2, "variables": {
                "freq": {"mode": "linear", "min": "1", "max": "2"},
                "phase": {"mode": "data list", "datalist": [0.25, 0.5]},
            }},
            "dim1": {"steps": 3, "variables": {
                "att": {"mode": "linear", "min": "0", "max": "10"},
            }},
        })
        self.assertEqual([tuple(p.values()) for p in plan], [
            (1, .25, 0), (1, .25, 5), (1, .25, 10),
            (2, .5, 0), (2, .5, 5), (2, .5, 10),
        ])

    def test_limit_checked_before_allocating_axes(self):
        axis = {"steps": "11", "variables": {"A": {"mode": "linear", "min": 0, "max": 1}}}
        with patch("gui.scan_plan.np.linspace") as linspace:
            with self.assertRaisesRegex(ValueError, "121"):
                build_scan_plan({"x": axis, "y": axis}, max_points=100)
            linspace.assert_not_called()

    def test_reject_invalid_dimensions(self):
        axis = {"steps": 2, "variables": {"x": {"mode": "data list", "datalist": [0, 1]}}}
        for dimensions in [
            {}, {"d": {**axis, "steps": 0}}, {"d": {**axis, "steps": 2.5}},
            {"d": {**axis, "variables": {}}}, {"a": axis, "b": axis},
        ]:
            with self.subTest(dimensions=dimensions), self.assertRaises(ValueError):
                build_scan_plan(dimensions)
        for variables in ({}, {"x": {"isDir": True}}):
            with self.assertRaises(ValueError):
                build_scan_plan({"d": axis}, variables=variables)


class TestBooleanScan(unittest.TestCase):
    def plan(self, mode, values=()):
        return build_scan_plan({
            "dim0": {"steps": 3, "variables": {
                "freq": {"mode": "linear", "min": 4, "max": 6},
                "gate": {"mode": mode, "datalist": values},
            }},
            "dim1": {"steps": "2", "variables": {
                "other": {"mode": "OFF / ON"},
            }},
        }, variables={"freq": {"value": "3"}, "gate": {"value": True}, "other": {"value": False}})

    def test_boolean_orders_and_types(self):
        for mode, data, pattern in [
            ("ON / OFF", [], [True, False, True]),
            ("OFF / ON", [], [False, True, False]),
            ("data list", ["OFF", True, 1], [False, True, True]),
        ]:
            plan = self.plan(mode, data)
            self.assertEqual(len(plan), 6)
            self.assertEqual([p["freq"] for p in plan], [4, 4, 5, 5, 6, 6])
            for i, point in enumerate(plan):
                self.assertIs(point["gate"], pattern[i // 2])
                self.assertIs(point["other"], bool(i % 2))

    def test_no_interpolated_or_ambiguous_boolean_states(self):
        for data in ([0, 0.5, 1], [1, 0, "maybe"], [1, 0], ["false", "", "true"]):
            with self.assertRaises(ValueError):
                self.plan("data list", data)
        with self.assertRaises(ValueError):
            self.plan("linear")


if __name__ == "__main__":
    unittest.main()
