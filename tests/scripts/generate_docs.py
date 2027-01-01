#!/usr/bin/env python3
"""Tests for the script to generate property documentation."""

import os
import unittest

from winspsrc import resources
from winspsrc.scripts import generate_docs

from tests import test_lib

_FIRST_IDENTIFIER = "11111111-1111-1111-1111-111111111111"
_SECOND_IDENTIFIER = "22222222-2222-2222-2222-222222222222"

_TABLE_HEADER = (
    "Property identifier | Shell property key | Shell name | Alias\n"
    "--- | --- | --- | ---\n"
)


def _CreateDefinition(property_identifier, format_class=None):
    """Creates a property definition.

    Args:
      property_identifier (int): property identifier.
      format_class (Optional[str]): name of the format class.

    Returns:
      SerializedPropertyDefinition: property definition.
    """
    definition = resources.SerializedPropertyDefinition()
    definition.format_class = format_class
    definition.format_identifier = _FIRST_IDENTIFIER
    definition.property_identifier = property_identifier
    return definition


def _CreateYAMLDefinition(format_identifier, property_identifier, name=None):
    """Creates a YAML property definition.

    Args:
      format_identifier (str): format identifier.
      property_identifier (int): property identifier.
      name (Optional[str]): name of the property.

    Returns:
      str: YAML property definition.
    """
    lines = [
        "---",
        f"format_identifier: {format_identifier:s}",
        f"property_identifier: {property_identifier:d}",
    ]
    if name:
        lines.append(f"name: {name:s}")

    return "\n".join(lines + [""])


class IndexRstOutputWriterTest(test_lib.BaseTestCase):
    """Tests for the index.rst output writer."""

    def testWritePropertySet(self):
        """Tests the WritePropertySet function."""
        with test_lib.TempDirectory() as temp_directory:
            path = os.path.join(temp_directory, "index.rst")
            with generate_docs.IndexRstOutputWriter(path) as writer:
                writer.WritePropertySet(_FIRST_IDENTIFIER)

            text = test_lib.ReadTextFile(path)

        self.assertEqual(
            text,
            "########################\n"
            "Serialized Property Sets\n"
            "########################\n"
            "\n"
            ".. toctree::\n"
            "   :maxdepth: 1\n"
            "\n"
            f"   {_FIRST_IDENTIFIER:s} <{_FIRST_IDENTIFIER:s}>\n",
        )


class MarkdownOutputWriterTest(test_lib.BaseTestCase):
    """Tests for the Markdown output writer."""

    def testWritePropertySet(self):
        """Tests the WritePropertySet function."""
        first_definition = _CreateDefinition(10)
        first_definition.aliases = set(["b_alias", "a_alias"])
        first_definition.names = set(["System.B", "System.A"])
        first_definition.shell_property_keys = set(["PKEY_B", "PKEY_A"])

        second_definition = _CreateDefinition(9, format_class="FMTID_Test")

        with test_lib.TempDirectory() as temp_directory:
            path = os.path.join(temp_directory, "set.md")
            with generate_docs.MarkdownOutputWriter(path) as writer:
                writer.WritePropertySet([first_definition, second_definition])

            text = test_lib.ReadTextFile(path)

        self.assertEqual(
            text,
            f"## {_FIRST_IDENTIFIER:s} (FMTID_Test)\n"
            "\n"
            f"{_TABLE_HEADER:s}"
            "9 |  |  | \n"
            "10 | PKEY_A, PKEY_B | System.A, System.B | a_alias, b_alias\n"
            "\n",
        )


class GenerateDocsScriptTest(test_lib.BaseTestCase):
    """Tests for the generate_docs script."""

    def _Run(self, definitions):
        """Runs the script with test definitions in a temporary directory.

        Args:
          definitions (dict[str, str]): YAML property definitions per filename.

        Returns:
          tuple[int, dict[str, str]]: exit code and text per output filename.
        """
        original_directory = os.getcwd()
        with test_lib.TestDefinitionsDirectory(definitions) as temp_directory:
            os.chdir(temp_directory)
            try:
                exit_code, _, _ = test_lib.RunMain(generate_docs.Main, [])
            finally:
                os.chdir(original_directory)

            output_path = os.path.join(
                temp_directory, "docs", "sources", "property-sets"
            )
            output_files = {
                filename: test_lib.ReadTextFile(os.path.join(output_path, filename))
                for filename in os.listdir(output_path)
            }

        return exit_code, output_files

    def testMain(self):
        """Tests the Main function."""
        # Every file defines property 1 twice, to test merging.
        definitions = {
            "defined_properties.yaml": [
                _CreateYAMLDefinition(_FIRST_IDENTIFIER, 1, name="Defined.A"),
                _CreateYAMLDefinition(_FIRST_IDENTIFIER, 1, name="Defined.B"),
            ],
            "observed_properties.yaml": [
                _CreateYAMLDefinition(_FIRST_IDENTIFIER, 1, name="Observed.A"),
                _CreateYAMLDefinition(_FIRST_IDENTIFIER, 1, name="Observed.B"),
                _CreateYAMLDefinition(_FIRST_IDENTIFIER, 3),
            ],
            "third_party_properties.yaml": [
                _CreateYAMLDefinition(_FIRST_IDENTIFIER, 1, name="ThirdParty.A"),
                _CreateYAMLDefinition(_FIRST_IDENTIFIER, 1, name="ThirdParty.B"),
                _CreateYAMLDefinition(_SECOND_IDENTIFIER, 2),
            ],
        }
        exit_code, output_files = self._Run(
            {filename: "".join(values) for filename, values in definitions.items()}
        )

        self.assertEqual(exit_code, 0)

        index_text = output_files.pop("index.rst")
        self.assertTrue(
            index_text.endswith(
                "\n\n"
                f"   {_FIRST_IDENTIFIER:s} <{_FIRST_IDENTIFIER:s}>\n"
                f"   {_SECOND_IDENTIFIER:s} <{_SECOND_IDENTIFIER:s}>\n"
            )
        )
        names = (
            "Defined.A, Defined.B, Observed.A, Observed.B, ThirdParty.A, ThirdParty.B"
        )
        self.assertEqual(
            output_files,
            {
                f"{_FIRST_IDENTIFIER:s}.md": (
                    f"## {_FIRST_IDENTIFIER:s}\n\n{_TABLE_HEADER:s}"
                    f"1 |  | {names:s} | \n3 |  |  | \n\n"
                ),
                f"{_SECOND_IDENTIFIER:s}.md": (
                    f"## {_SECOND_IDENTIFIER:s}\n\n{_TABLE_HEADER:s}2 |  |  | \n\n"
                ),
            },
        )

    def testMainWithoutDefinitions(self):
        """Tests the Main function without property definitions."""
        exit_code, output_files = self._Run({})

        self.assertEqual(exit_code, 0)
        self.assertEqual(list(output_files), ["index.rst"])
        self.assertTrue(output_files["index.rst"].endswith("   :maxdepth: 1\n\n"))

    def testRunAsScript(self):
        """Tests running the script with the help argument."""
        exit_code, output, _ = test_lib.RunScript(generate_docs.__file__, ["--help"])

        self.assertEqual(exit_code, 0)
        self.assertIn("Windows serialized property documentation.", output)


if __name__ == "__main__":
    unittest.main()
