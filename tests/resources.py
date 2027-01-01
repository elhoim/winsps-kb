#!/usr/bin/env python3
"""Tests for the Windows serialized property resources."""

import unittest

from winspsrc import resources

from tests import test_lib


class SerializedPropertyDefinitionTest(test_lib.BaseTestCase):
    """Windows serialized property definition tests."""

    def testLookupKey(self):
        """Tests the lookup_key property."""
        definition = resources.SerializedPropertyDefinition()
        definition.format_identifier = "f29f85e0-4ff9-1068-ab91-08002b27b3d9"
        definition.property_identifier = 12
        self.assertEqual(
            definition.lookup_key, "{f29f85e0-4ff9-1068-ab91-08002b27b3d9}/12"
        )

        definition.property_identifier = "Name"
        self.assertEqual(
            definition.lookup_key, "{f29f85e0-4ff9-1068-ab91-08002b27b3d9}/Name"
        )

    def testMerge(self):
        """Tests the Merge function."""
        definition = resources.SerializedPropertyDefinition()
        definition.aliases = set(["alias1"])
        definition.names = set(["name1"])

        other = resources.SerializedPropertyDefinition()
        other.aliases = set(["alias2"])
        other.format_class = "FMTID_Other"
        other.names = set(["name2"])
        other.shell_property_keys = set(["PKEY_Other"])
        other.value_types = set(["VT_UI4"])

        definition.Merge(other)

        self.assertEqual(definition.aliases, set(["alias1", "alias2"]))
        self.assertEqual(definition.format_class, "FMTID_Other")
        self.assertEqual(definition.names, set(["name1", "name2"]))
        self.assertEqual(definition.shell_property_keys, set(["PKEY_Other"]))
        self.assertEqual(definition.value_types, set(["VT_UI4"]))

        other.format_class = "FMTID_Second"
        definition.Merge(other)
        self.assertEqual(definition.format_class, "FMTID_Other")


if __name__ == "__main__":
    unittest.main()
