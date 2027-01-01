#!/usr/bin/env python3
"""Tests for the script to resolve names of property keys."""

import importlib
import os
import sys
import types
import unittest

from winspsrc import resources

from tests import test_lib


class TestCOMError(Exception):
    """Stand-in for pywintypes.com_error."""


class TestPropertySystem:
    """Stand-in for the win32com.propsys.propsys module.

    Attributes:
      names (dict[tuple[str, int], str]): names per property key.
      requested_keys (list[tuple[str, int]]): requested property keys.
    """

    def __init__(self, names=None):
        """Initializes a property system.

        Args:
          names (Optional[dict[tuple[str, int], str]]): names per property key.
        """
        super().__init__()
        self.names = names or {}
        self.requested_keys = []

    # pylint: disable=invalid-name

    def PSGetNameFromPropertyKey(self, property_key):
        """Retrieves the name of a property key.

        Args:
          property_key (tuple[str, int]): property key.

        Returns:
          str: name.

        Raises:
          TestCOMError: if the property key is unknown.
        """
        self.requested_keys.append(property_key)
        if property_key not in self.names:
            raise TestCOMError()

        return self.names[property_key]


def _CreateWindowsModules():
    """Creates stand-ins for the Windows only modules.

    Returns:
      dict[str, module]: stand-in modules per name.
    """
    pywintypes_module = types.ModuleType("pywintypes")
    pywintypes_module.com_error = TestCOMError

    propsys_package = types.ModuleType("win32com.propsys")
    propsys_package.propsys = TestPropertySystem()

    return {
        "pywintypes": pywintypes_module,
        "win32com": types.ModuleType("win32com"),
        "win32com.propsys": propsys_package,
    }


def _CallWithModules(modules, function, *arguments):
    """Calls a function with modules temporarily added to sys.modules.

    Args:
      modules (dict[str, module]): modules per name.
      function (function): function to call.
      arguments (list[object]): arguments of the function.

    Returns:
      object: return value of the function.
    """
    original_modules = {name: sys.modules.get(name) for name in modules}
    sys.modules.update(modules)
    try:
        return function(*arguments)

    finally:
        for name, module in original_modules.items():
            if module:
                sys.modules[name] = module
            else:
                del sys.modules[name]


resolve_names = _CallWithModules(
    _CreateWindowsModules(),
    importlib.import_module,
    "winspsrc.scripts.resolve_names",
)

_FIRST_IDENTIFIER = "11111111-1111-1111-1111-111111111111"


class YAMLOutputWriterTest(test_lib.BaseTestCase):
    """Tests for the YAML output writer."""

    def testWritePropertyDefinition(self):
        """Tests the WritePropertyDefinition function."""
        definition = resources.SerializedPropertyDefinition()
        definition.format_identifier = _FIRST_IDENTIFIER
        definition.property_identifier = 2

        with test_lib.TempDirectory() as temp_directory:
            path = os.path.join(temp_directory, "output.yaml")
            with resolve_names.YAMLOutputWriter(path) as writer:
                writer.WritePropertyDefinition(definition)

                definition.aliases = set(["a_alias"])
                definition.format_class = "FMTID_Test"
                definition.names = set(["System.A"])
                definition.shell_property_keys = set(["PKEY_A"])
                definition.value_types = set([0x1F])
                writer.WritePropertyDefinition(definition)

                definition.aliases = set(["b_alias", "a_alias"])
                definition.names = set(["System.B", "System.A"])
                definition.shell_property_keys = set(["PKEY_B", "PKEY_A"])
                definition.value_types = set(["VT_UI4", 0x1F])
                writer.WritePropertyDefinition(definition)

            text = test_lib.ReadTextFile(path, newline="")

        self.assertEqual(
            text,
            "# winsps-kb property definitions\n"
            "---\n"
            f"format_identifier: {_FIRST_IDENTIFIER:s}\n"
            "property_identifier: 2\n"
            "---\n"
            "alias: a_alias\n"
            "format_class: FMTID_Test\n"
            f"format_identifier: {_FIRST_IDENTIFIER:s}\n"
            "name: System.A\n"
            "property_identifier: 2\n"
            "shell_property_key: PKEY_A\n"
            "value_type: 0x001f\n"
            "---\n"
            "alias: [a_alias, b_alias]\n"
            "format_class: FMTID_Test\n"
            f"format_identifier: {_FIRST_IDENTIFIER:s}\n"
            "name: [System.A, System.B]\n"
            "property_identifier: 2\n"
            "shell_property_key: [PKEY_A, PKEY_B]\n"
            "value_type: [0x001f, VT_UI4]\n",
        )


class ResolveNamesScriptTest(test_lib.BaseTestCase):
    """Tests for the resolve_names script."""

    def testMain(self):
        """Tests the Main function, which rewrites the defined properties."""
        property_system = TestPropertySystem(
            names={
                (f"{{{_FIRST_IDENTIFIER:s}}}", 1): "System.Resolved",
                (f"{{{_FIRST_IDENTIFIER:s}}}", 3): "",
            }
        )
        definitions = []
        for property_identifier, extra_line in (
            ("4", "name: System.Named"),
            ("3", None),
            ("2", None),
            ("1", None),
            ("1", "alias: PIDSI_A"),
        ):
            definitions.extend(
                [
                    "---",
                    f"format_identifier: {_FIRST_IDENTIFIER:s}",
                    f"property_identifier: {property_identifier:s}",
                ]
            )
            if extra_line:
                definitions.append(extra_line)

        definitions.extend(
            [
                "---",
                "format_identifier: 22222222-2222-2222-2222-222222222222",
                "property_identifier: Name",
            ]
        )

        original_property_system = resolve_names.propsys
        with test_lib.TestDefinitionsDirectory(
            {"defined_properties.yaml": "\n".join(definitions)}
        ) as temp_directory:
            resolve_names.propsys = property_system
            try:
                exit_code, _, log_output = test_lib.RunMain(resolve_names.Main, [])

            finally:
                resolve_names.propsys = original_property_system

            # The newline character must be the same on every platform.
            path = os.path.join(temp_directory, "data", "defined_properties.yaml")
            text = test_lib.ReadTextFile(path, newline="")

        self.assertEqual(exit_code, 0)
        self.assertEqual(
            property_system.requested_keys,
            [(f"{{{_FIRST_IDENTIFIER:s}}}", number) for number in (1, 2, 3)],
        )
        self.assertIn(f"Unable to resolve: {{{_FIRST_IDENTIFIER:s}}}/2", log_output)
        prefix = f"---\nformat_identifier: {_FIRST_IDENTIFIER:s}\n"
        self.assertEqual(
            text,
            "# winsps-kb property definitions\n"
            "---\n"
            "alias: PIDSI_A\n"
            f"format_identifier: {_FIRST_IDENTIFIER:s}\n"
            "name: System.Resolved\n"
            "property_identifier: 1\n"
            f"{prefix:s}property_identifier: 2\n"
            f"{prefix:s}property_identifier: 3\n"
            f"{prefix:s}name: System.Named\nproperty_identifier: 4\n"
            "---\n"
            "format_identifier: 22222222-2222-2222-2222-222222222222\n"
            "property_identifier: Name\n",
        )

    def testRunAsScript(self):
        """Tests running the script with the help argument."""
        modules = _CreateWindowsModules()
        exit_code, output, _ = _CallWithModules(
            modules, test_lib.RunScript, resolve_names.__file__, ["--help"]
        )
        self.assertEqual(exit_code, 0)
        self.assertIn("Resolve names of Windows serialized property keys.", output)


if __name__ == "__main__":
    unittest.main()
