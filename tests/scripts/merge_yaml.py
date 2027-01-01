#!/usr/bin/env python3
"""Tests for the script to combine winsps-kb YAML files."""

import contextlib
import io
import os
import unittest

from winspsrc import resources
from winspsrc.scripts import merge_yaml

from tests import test_lib

_FIRST_IDENTIFIER = "11111111-1111-1111-1111-111111111111"
_SECOND_IDENTIFIER = "22222222-2222-2222-2222-222222222222"


class YAMLOutputWriterTest(test_lib.BaseTestCase):
    """Tests for the YAML output writer."""

    def _Write(self, property_definition):
        """Writes a property definition.

        Args:
          property_definition (SerializedPropertyDefinition): property definition.

        Returns:
          str: standard output.
        """
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            with merge_yaml.YAMLOutputWriter() as writer:
                writer.WritePropertyDefinition(property_definition)

        return output.getvalue()

    def testWritePropertyDefinition(self):
        """Tests the WritePropertyDefinition function."""
        definition = resources.SerializedPropertyDefinition()
        definition.format_identifier = _FIRST_IDENTIFIER
        definition.property_identifier = 2

        self.assertEqual(
            self._Write(definition),
            f"---\nformat_identifier: {_FIRST_IDENTIFIER:s}\n"
            "property_identifier: 2\n",
        )

        definition.aliases = set(["a_alias"])
        definition.format_class = "FMTID_Test"
        definition.names = set(["System.A"])
        definition.shell_property_keys = set(["PKEY_A"])
        definition.value_types = set([0x1F])

        self.assertEqual(
            self._Write(definition),
            "---\n"
            "alias: a_alias\n"
            "format_class: FMTID_Test\n"
            f"format_identifier: {_FIRST_IDENTIFIER:s}\n"
            "name: System.A\n"
            "property_identifier: 2\n"
            "shell_property_key: PKEY_A\n"
            "value_type: 0x001f\n",
        )

        definition.aliases = set(["b_alias", "a_alias"])
        definition.names = set(["System.B", "System.A"])
        definition.shell_property_keys = set(["PKEY_B", "PKEY_A"])
        definition.value_types = set(["VT_UI4", 0x1F])

        self.assertEqual(
            self._Write(definition),
            "---\n"
            "alias: [a_alias, b_alias]\n"
            "format_class: FMTID_Test\n"
            f"format_identifier: {_FIRST_IDENTIFIER:s}\n"
            "name: [System.A, System.B]\n"
            "property_identifier: 2\n"
            "shell_property_key: [PKEY_A, PKEY_B]\n"
            "value_type: [0x001f, VT_UI4]\n",
        )


class MergeYAMLScriptTest(test_lib.BaseTestCase):
    """Tests for the merge_yaml script."""

    def testMainWithoutSource(self):
        """Tests the Main function without a source."""
        exit_code, output, _ = test_lib.RunMain(merge_yaml.Main, [])

        self.assertEqual(exit_code, 1)
        self.assertTrue(output.startswith("Source directory missing.\n\nusage:"))

    def testMain(self):
        """Tests the Main function."""
        with test_lib.TempDirectory() as temp_directory:
            test_lib.WriteFile(
                os.path.join(temp_directory, "first.yaml"),
                "---\n"
                f"format_identifier: {_SECOND_IDENTIFIER:s}\n"
                "property_identifier: 1\n"
                "---\n"
                f"format_identifier: {_FIRST_IDENTIFIER:s}\n"
                "property_identifier: 10\n"
                "alias: PIDSI_A\n"
                "format_class: FMTID_Test\n"
                "name: System.A\n"
                "shell_property_key: PKEY_A\n"
                "---\n"
                f"format_identifier: {_FIRST_IDENTIFIER:s}\n"
                "property_identifier: 9\n"
                "shell_property_key: PID_NOT_A_KEY\n",
            )
            test_lib.WriteFile(
                os.path.join(temp_directory, "second.yaml"),
                "---\n"
                f"format_identifier: {_FIRST_IDENTIFIER:s}\n"
                "property_identifier: 10\n"
                "name: System.B\n",
            )
            test_lib.WriteFile(os.path.join(temp_directory, "ignored.txt"), "[")

            exit_code, output, _ = test_lib.RunMain(merge_yaml.Main, [temp_directory])

        self.assertEqual(exit_code, 0)
        self.assertEqual(
            output,
            "---\n"
            "alias: PID_NOT_A_KEY\n"
            f"format_identifier: {_FIRST_IDENTIFIER:s}\n"
            "property_identifier: 9\n"
            "---\n"
            "alias: PIDSI_A\n"
            "format_class: FMTID_Test\n"
            f"format_identifier: {_FIRST_IDENTIFIER:s}\n"
            "name: [System.A, System.B]\n"
            "property_identifier: 10\n"
            "shell_property_key: PKEY_A\n"
            "---\n"
            f"format_identifier: {_SECOND_IDENTIFIER:s}\n"
            "property_identifier: 1\n",
        )

    def testMainWithInvalidFormatIdentifier(self):
        """Tests the Main function with a format identifier that is not a GUID."""
        with test_lib.TempDirectory() as temp_directory:
            test_lib.WriteFile(
                os.path.join(temp_directory, "first.yaml"),
                "format_identifier: bogus\nproperty_identifier: 1\n",
            )
            with self.assertRaisesRegex(ValueError, "hexadecimal UUID string"):
                test_lib.RunMain(merge_yaml.Main, [temp_directory])

    def testRunAsScript(self):
        """Tests running the script without a source."""
        exit_code, output, _ = test_lib.RunScript(merge_yaml.__file__, [])

        self.assertEqual(exit_code, 1)
        self.assertTrue(output.startswith("Source directory missing."))


if __name__ == "__main__":
    unittest.main()
