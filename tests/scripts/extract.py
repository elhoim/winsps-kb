#!/usr/bin/env python3
"""Tests for the script to extract Windows serialized property information."""

import os
import unittest

import yaml

from winspsrc import extractor
from winspsrc.scripts import extract

from tests import test_lib


def _CreateProperty(property_identifier, value_type=0x001F, origin="\\a.lnk"):
    """Creates a serialized property.

    Args:
      property_identifier (str): property identifier.
      value_type (Optional[int]): value type.
      origin (Optional[str]): path of the file from which the property originates.

    Returns:
      SerializedProperty: serialized property.
    """
    serialized_property = extractor.SerializedProperty()
    serialized_property.format_identifier = "11111111-1111-1111-1111-111111111111"
    serialized_property.property_identifier = property_identifier
    serialized_property.value_type = value_type
    serialized_property.origin = origin
    return serialized_property


def _CreateDefinitions(definitions):
    """Creates YAML property definitions.

    Args:
      definitions (list[tuple[int, str, str]]): property identifier, shell
          property key and value type, where the last two can be None.

    Returns:
      str: YAML property definitions.
    """
    lines = []
    for property_identifier, shell_property_key, value_type in definitions:
        lines.append("---")
        lines.append("format_identifier: 11111111-1111-1111-1111-111111111111")
        lines.append(f"property_identifier: {property_identifier:d}")
        if shell_property_key:
            lines.append(f"shell_property_key: {shell_property_key:s}")
        if value_type:
            lines.append(f"value_type: {value_type:s}")

    return "\n".join(lines + [""])


class TestSerializedPropertyExtractor:
    """Serialized property extractor for testing.

    Attributes:
      debug (bool): True if debug information should be printed.
      source_path (str): scanned source path.
      windows_version (str): Windows version.
    """

    def __init__(self, properties, windows_version, debug):
        """Initializes an extractor.

        Args:
          properties (list[SerializedProperty]): properties to collect.
          windows_version (str): Windows version or None if not available.
          debug (bool): True if debug information should be printed.
        """
        super().__init__()
        self._properties = properties
        self.debug = debug
        self.source_path = None
        self.windows_version = windows_version

    # pylint: disable=invalid-name,unused-argument

    def ScanForWindowsVolume(self, source_path, options=None):
        """Scans for a Windows volume.

        Args:
          source_path (str): source path.
          options (Optional[VolumeScannerOptions]): volume scanner options.

        Returns:
          bool: always True.
        """
        self.source_path = source_path
        return True

    def CollectSerializedProperties(self):
        """Retrieves serialized properties.

        Yields:
          SerializedProperty: serialized property.
        """
        yield from self._properties


class ExtractScriptTest(test_lib.BaseTestCase):
    """Tests for the extract script."""

    def _RunWithTestExtractor(self, arguments, properties, windows_version=None):
        """Runs the script with a test extractor and test definitions.

        Args:
          arguments (list[str]): command line arguments.
          properties (list[SerializedProperty]): properties to collect.
          windows_version (Optional[str]): Windows version to report.

        Returns:
          tuple[int, str, str, list[TestSerializedPropertyExtractor]]: exit code,
              standard output, log output and the extractors that were created.
        """
        # The second definition of a property is ignored.
        definitions = {
            "defined_properties.yaml": _CreateDefinitions(
                [
                    (2, "PKEY_Defined", "0x001f"),
                    (2, "PKEY_Ignored", None),
                    (6, None, None),
                ]
            ),
            "observed_properties.yaml": _CreateDefinitions(
                [
                    (1, "PKEY_Observed", "0x001f"),
                    (1, "PKEY_Ignored", None),
                    (5, None, None),
                ]
            ),
            "third_party_properties.yaml": _CreateDefinitions(
                [
                    (3, "PKEY_ThirdParty", "0x001f"),
                    (3, "PKEY_Ignored", None),
                    (7, None, None),
                ]
            ),
        }
        extractors = []

        def _CreateExtractor(debug=False, mediator=None):
            """Creates a test extractor.

            Args:
              debug (Optional[bool]): True if debug information should be printed.
              mediator (Optional[VolumeScannerMediator]): volume scanner mediator.

            Returns:
              TestSerializedPropertyExtractor: test extractor.
            """
            # pylint: disable=unused-argument
            test_extractor = TestSerializedPropertyExtractor(
                properties, windows_version, debug
            )
            extractors.append(test_extractor)
            return test_extractor

        original_class = extractor.SerializedPropertyExtractor
        with test_lib.TestDefinitionsDirectory(definitions):
            extractor.SerializedPropertyExtractor = _CreateExtractor
            try:
                exit_code, output, log_output = test_lib.RunMain(
                    extract.Main, arguments
                )
            finally:
                extractor.SerializedPropertyExtractor = original_class

        return exit_code, output, log_output, extractors

    def testMainWithoutSource(self):
        """Tests the Main function without a source."""
        exit_code, output, _ = test_lib.RunMain(extract.Main, [])

        self.assertEqual(exit_code, 1)
        self.assertTrue(output.startswith("Source value is missing.\n\nusage:"))

    def testMainWithUnsupportedSources(self):
        """Tests the Main function with unsupported sources."""
        with test_lib.TempDirectory() as temp_directory:
            # A file that is not UTF-8 is considered a storage media image.
            image_path = os.path.join(temp_directory, "image.raw")
            test_lib.WriteFile(image_path, b"\xff\x00" * 512)

            # A source definitions file that refers to a file that does not exist.
            missing_path = os.path.join(temp_directory, "missing")
            definitions_path = os.path.join(temp_directory, "sources.yaml")
            test_lib.WriteFile(
                definitions_path,
                yaml.safe_dump({"source": missing_path, "windows_version": None}),
            )

            for path, source_path in (
                (image_path, image_path),
                (definitions_path, missing_path),
            ):
                exit_code, output, log_output = test_lib.RunMain(extract.Main, [path])

                self.assertEqual(exit_code, 1)
                self.assertEqual(
                    output,
                    "Unable to retrieve the volume with the Windows directory from: "
                    f"{source_path:s}.\n\n",
                )
                self.assertIn(f"Processing: {source_path:s}", log_output)

    def testMainWithSourceDefinitions(self):
        """Tests the Main function with a source definitions file."""
        with test_lib.TempDirectory() as temp_directory:
            path = os.path.join(temp_directory, "sources.yaml")
            test_lib.WriteFile(
                path,
                "source: first\nwindows_version: Windows 10\n"
                "---\n"
                "source: second\nwindows_version: null\n",
            )
            exit_code, output, log_output, extractors = self._RunWithTestExtractor(
                ["-d", path], [], windows_version="6.1.7600.0"
            )

        self.assertEqual(exit_code, 0)
        self.assertEqual(output, "")
        self.assertEqual(log_output.count("Detected Windows version: 6.1.7600.0"), 2)
        self.assertEqual(
            [
                (test_extractor.source_path, test_extractor.debug)
                for test_extractor in extractors
            ],
            [("first", True), ("second", True)],
        )

    def testMainOutput(self):
        """Tests the output of the Main function."""
        properties = [
            _CreateProperty("1"),
            # A duplicate property is ignored.
            _CreateProperty("1", value_type=0x0003),
            _CreateProperty("5", value_type=0x000B),
            _CreateProperty("2", value_type=0x0013),
            _CreateProperty("6", value_type=0),
            _CreateProperty("3"),
            _CreateProperty("7", value_type=0x0003),
            _CreateProperty("4", value_type=0x0015, origin="\\b.lnk"),
        ]
        with test_lib.TempDirectory() as temp_directory:
            path = os.path.join(temp_directory, "image.raw")
            test_lib.WriteFile(path, b"\xff\x00")

            exit_code, output, _, extractors = self._RunWithTestExtractor(
                ["--windows-version", "Windows XP", path], properties
            )

        self.assertEqual(exit_code, 0)
        self.assertEqual(len(extractors), 1)
        self.assertEqual(extractors[0].source_path, path)
        self.assertFalse(extractors[0].debug)

        key = "{11111111-1111-1111-1111-111111111111}"
        expected_output = [
            "Unable to determine Windows version.",
            "Observed properties:",
            f"\t{key:s}/1 (PKEY_Observed) [0x001f]",
            f"\t{key:s}/5 [0x000b] (undefined value type)",
            "",
            "Defined properties:",
            f"\t{key:s}/2 (PKEY_Defined) [0x0013] (undefined value type)",
            f"\t{key:s}/6",
            "",
            "Third party properties:",
            f"\t{key:s}/3 (PKEY_ThirdParty) [0x001f]",
            f"\t{key:s}/7 [0x0003] (undefined value type)",
            "",
            "Unknown properties:",
            f"\t{key:s}/4 [0x0015] (\\b.lnk)",
            "",
            "",
        ]
        self.assertEqual(output, "\n".join(expected_output))

    def testRunAsScript(self):
        """Tests running the script without a source."""
        exit_code, output, _ = test_lib.RunScript(extract.__file__, [])

        self.assertEqual(exit_code, 1)
        self.assertTrue(output.startswith("Source value is missing."))


if __name__ == "__main__":
    unittest.main()
