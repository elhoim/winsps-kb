#!/usr/bin/env python3
"""Tests for the Windows serialized property extractor."""

import os
import struct
import unittest

import pyfwps
import pyfwsi
import pylnk
import pyregf
import pysigscan

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.path import fake_path_spec
from dfvfs.path import path_spec as dfvfs_path_spec
from dfvfs.resolver import context as dfvfs_context
from dfvfs.resolver_helpers import manager as resolver_helpers_manager
from dfvfs.resolver_helpers import resolver_helper
from dfvfs.vfs import fake_file_system

from dfwinreg import definitions as dfwinreg_definitions
from dfwinreg import fake as dfwinreg_fake
from dfwinreg import registry as dfwinreg_registry

from winspsrc import extractor

from tests import test_lib

_FORMAT_IDENTIFIER = "f29f85e0-4ff9-1068-ab91-08002b27b3d9"
_NAMED_FORMAT_IDENTIFIER = "d5cdd505-2e9c-101b-9397-08002b2cf9ae"

_EXPLORER_PATH = ["Software", "Microsoft", "Windows", "CurrentVersion", "Explorer"]


def _CreatePropertyStore(property_identifier):
    """Creates a property store with a single property.

    Args:
      property_identifier (int): property identifier.

    Returns:
      bytes: serialized property store.
    """
    return test_lib.CreatePropertyStore(_FORMAT_IDENTIFIER, [(property_identifier, 1)])


def _CreateShellItem(property_identifier):
    """Creates a shell item with a single property.

    Args:
      property_identifier (int): property identifier.

    Returns:
      bytes: shell item.
    """
    return test_lib.CreateShellItem(_CreatePropertyStore(property_identifier))


def _CreateShellItemList(property_identifier):
    """Creates a shell item list with a single property.

    Args:
      property_identifier (int): property identifier.

    Returns:
      bytes: shell item list.
    """
    return test_lib.CreateShellItemList([_CreateShellItem(property_identifier)])


def _CreateKeys(path_segments, values, sub_keys=None):
    """Creates nested REGF key definitions for a key path.

    Args:
      path_segments (list[str]): names of the nested keys.
      values (list[tuple[str, bytes]]): values of the last key.
      sub_keys (Optional[list[tuple]]): sub keys of the last key.

    Returns:
      tuple: definition of the first key, as used by CreateREGFFile.
    """
    key = (path_segments[-1], values, sub_keys or [])
    for name in reversed(path_segments[:-1]):
        key = (name, [], [key])

    return key


def _GetIdentifiers(serialized_properties):
    """Retrieves the property identifiers of serialized properties.

    Args:
      serialized_properties (list[SerializedProperty]): serialized properties.

    Returns:
      list[str]: property identifiers.
    """
    return [
        serialized_property.property_identifier
        for serialized_property in serialized_properties
    ]


class TestPathResolver:
    """Windows path resolver for testing that cannot resolve any path."""

    # pylint: disable=invalid-name,unused-argument

    def GetWindowsPath(self, path_spec):
        """Retrieves the Windows path, which is never known.

        Args:
          path_spec (dfvfs.PathSpec): path specification.
        """
        return None

    def ResolvePath(self, windows_path):
        """Resolves a Windows path, which never succeeds.

        Args:
          windows_path (str): Windows path.
        """
        return None


class TestFailingPathSpec(dfvfs_path_spec.PathSpec):
    """Path specification of which opening the file object fails."""

    TYPE_INDICATOR = "TEST_FAILING"

    @property
    def comparable(self):
        """str: comparable representation of the path specification."""
        return "type: TEST_FAILING\n"


class TestFailingResolverHelper(resolver_helper.ResolverHelper):
    """Resolver helper that fails to create a file object."""

    TYPE_INDICATOR = "TEST_FAILING"

    def NewFileObject(self, resolver_context, path_spec):
        """Fails to create a file object.

        Args:
          resolver_context (dfvfs.Context): resolver context.
          path_spec (dfvfs.PathSpec): path specification.

        Raises:
          OSError: always.
        """
        raise OSError("test open failure")


class TestFileEntry:
    """File entry for testing."""

    def __init__(self, file_object):
        """Initializes a file entry.

        Args:
          file_object (file): file-like object or None.
        """
        super().__init__()
        self._file_object = file_object

    # pylint: disable=invalid-name

    def GetFileObject(self):
        """Retrieves the file-like object.

        Returns:
          file: file-like object.
        """
        return self._file_object


class TestSerializedPropertyExtractor(extractor.SerializedPropertyExtractor):
    """Extractor with predefined file entries.

    Attributes:
      file_entries (list[tuple[TestFileEntry, list[str]]]): file entries.
    """

    def __init__(self, file_entries):
        """Initializes an extractor.

        Args:
          file_entries (list[tuple[TestFileEntry, list[str]]]): file entries.
        """
        super().__init__()
        self.file_entries = file_entries

    def _ListFileEntries(self):
        """Lists file entries.

        Yields:
          tuple[TestFileEntry, list[str]]: file entry and path segments.
        """
        yield from self.file_entries


class TestVersionExtractor(extractor.SerializedPropertyExtractor):
    """Extractor that records Windows version determination.

    Attributes:
      number_of_calls (int): number of calls of _GetWindowsVersion.
    """

    def __init__(self):
        """Initializes an extractor."""
        super().__init__()
        self.number_of_calls = 0

    def _GetWindowsVersion(self):
        """Determines the Windows version.

        Returns:
          str: Windows version.
        """
        self.number_of_calls += 1
        return "5.1"


class SerializedPropertyTest(test_lib.BaseTestCase):
    """Windows serialized property tests."""

    def testLookupKey(self):
        """Tests the lookup_key property."""
        serialized_property = extractor.SerializedProperty()
        serialized_property.format_identifier = _FORMAT_IDENTIFIER
        serialized_property.property_identifier = "2"

        self.assertEqual(
            serialized_property.lookup_key, f"{{{_FORMAT_IDENTIFIER:s}}}/2"
        )


class SerializedPropertyExtractorTest(test_lib.BaseTestCase):
    """Windows serialized property extractor tests."""

    # pylint: disable=protected-access

    def _ScanDirectory(self, path):
        """Creates an extractor that has scanned a directory as Windows volume.

        Args:
          path (str): path of the directory.

        Returns:
          SerializedPropertyExtractor: extractor.
        """
        test_extractor = extractor.SerializedPropertyExtractor()
        self.assertTrue(test_extractor.ScanForWindowsVolume(path))
        return test_extractor

    def testWindowsVersionProperty(self):
        """Tests the windows_version property."""
        test_extractor = TestVersionExtractor()

        self.assertEqual(test_extractor.windows_version, "5.1")
        self.assertEqual(test_extractor.windows_version, "5.1")
        self.assertEqual(test_extractor.number_of_calls, 1)

        test_extractor.windows_version = "10.0"
        self.assertEqual(test_extractor.windows_version, "10.0")
        self.assertEqual(test_extractor.number_of_calls, 1)

    def testCreateFormatScanner(self):
        """Tests the _CreateFormatScanner function."""
        test_extractor = extractor.SerializedPropertyExtractor()
        test_extractor._CreateFormatScanner()

        test_data = [
            (b"data\xab\xfb\xbf\xba", ["custom_destination"]),
            (test_lib.CreateLNKFile(), ["lnk"]),
            (bytes.fromhex("d0cf11e0a1b11ae1") + bytes(64), ["olecf"]),
            (bytes.fromhex("0e11fc0dd0cf110e") + bytes(64), ["olecf_beta"]),
            (b"regf" + bytes(64), ["regf"]),
            (b"just some text", []),
        ]
        for data, expected_identifiers in test_data:
            scan_state = pysigscan.scan_state()
            test_extractor._format_scanner.scan_file_object(
                scan_state, test_lib.TestFileObject(data)
            )
            identifiers = [
                result.identifier for result in iter(scan_state.scan_results)
            ]
            self.assertEqual(identifiers, expected_identifiers)

    def testGetSystemRoot(self):
        """Tests the _GetSystemRoot function."""
        registry_file = dfwinreg_fake.FakeWinRegistryFile(
            key_path_prefix="HKEY_LOCAL_MACHINE\\SOFTWARE"
        )
        registry_key = dfwinreg_fake.FakeWinRegistryKey("CurrentVersion")
        registry_file.AddKeyByPath("\\Microsoft\\Windows NT", registry_key)
        registry_file.Open(None)

        registry = dfwinreg_registry.WinRegistry()
        registry.MapFile("HKEY_LOCAL_MACHINE\\SOFTWARE", registry_file)

        test_extractor = extractor.SerializedPropertyExtractor()
        test_extractor._registry = registry
        test_extractor._windows_directory = "C:\\Windows"

        self.assertEqual(test_extractor._GetSystemRoot(), "C:\\Windows")

        registry_value = dfwinreg_fake.FakeWinRegistryValue(
            "SystemRoot",
            data="D:\\WINNT".encode("utf-16-le"),
            data_type=dfwinreg_definitions.REG_SZ,
        )
        registry_key.AddValue(registry_value)

        self.assertEqual(test_extractor._GetSystemRoot(), "D:\\WINNT")

    def testGetWindowsVersion(self):
        """Tests the _GetWindowsVersion function."""
        # wrc_test.dll has version 1.0.0.0
        data = self._ReadTestFile(["wrc_test.dll"])

        for filename in ("ntoskrnl.exe", "kernel32.dll"):
            with test_lib.TempDirectory() as temp_directory:
                system_path = os.path.join(temp_directory, "Windows", "System32")
                os.makedirs(system_path)
                test_lib.WriteFile(os.path.join(system_path, filename), data)

                test_extractor = self._ScanDirectory(temp_directory)
                self.assertEqual(test_extractor.windows_version, "1.0.0.0")

        with test_lib.TempDirectory() as temp_directory:
            os.makedirs(os.path.join(temp_directory, "Windows", "System32"))

            test_extractor = self._ScanDirectory(temp_directory)
            self.assertIsNone(test_extractor.windows_version)

    def testScanForWindowsVolume(self):
        """Tests the ScanForWindowsVolume function."""
        with test_lib.TempDirectory() as temp_directory:
            test_extractor = extractor.SerializedPropertyExtractor()

            result = test_extractor.ScanForWindowsVolume(temp_directory)

            self.assertFalse(result)
            self.assertIsNone(test_extractor._registry)

            os.makedirs(os.path.join(temp_directory, "Windows", "System32"))

            result = test_extractor.ScanForWindowsVolume(temp_directory)

            self.assertTrue(result)
            self.assertIsNotNone(test_extractor._registry)

    def testListFileEntries(self):
        """Tests the _ListFileEntries and _ListFileEntry functions."""
        file_system_path_spec = fake_path_spec.FakePathSpec(location="/")
        file_system = fake_file_system.FakeFileSystem(
            dfvfs_context.Context(), file_system_path_spec
        )
        file_system.AddFileEntry(
            "/directory", file_entry_type=dfvfs_definitions.FILE_ENTRY_TYPE_DIRECTORY
        )
        file_system.AddFileEntry("/directory/file1", file_data=b"1")
        file_system.AddFileEntry("/file2", file_data=b"2")

        test_extractor = extractor.SerializedPropertyExtractor()
        test_extractor._file_system = file_system

        file_entries = list(test_extractor._ListFileEntries())

        path_segments = sorted(segments for _, segments in file_entries)
        self.assertEqual(path_segments, [["", "directory", "file1"], ["", "file2"]])
        self.assertTrue(all(file_entry.IsFile() for file_entry, _ in file_entries))

    def testOpenWindowsResourceFile(self):
        """Tests the _OpenWindowsResourceFile functions."""
        test_extractor = extractor.SerializedPropertyExtractor()
        test_extractor._path_resolver = TestPathResolver()

        windows_resource_file = test_extractor._OpenWindowsResourceFile(
            "C:\\Windows\\System32\\missing.dll"
        )
        self.assertIsNone(windows_resource_file)

        # A path specification without a Windows path can still be opened.
        test_path = self._GetTestFilePath(["wrc_test.dll"])
        self._SkipIfPathNotExists(test_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_path
        )
        with self.assertLogs(level="WARNING") as log_context:
            windows_resource_file = test_extractor._OpenWindowsResourceFileByPathSpec(
                path_spec
            )

        try:
            self.assertIn("Unable to retrieve Windows path.", log_context.output[0])
            self.assertIsNone(windows_resource_file.windows_path)
            self.assertEqual(windows_resource_file.file_version, "1.0.0.0")
        finally:
            windows_resource_file.Close()

    def testOpenWindowsResourceFileByPathSpecWithOpenError(self):
        """Tests the _OpenWindowsResourceFileByPathSpec function on an error."""
        test_extractor = extractor.SerializedPropertyExtractor()
        test_extractor._path_resolver = TestPathResolver()

        manager = resolver_helpers_manager.ResolverHelperManager
        manager.RegisterHelper(TestFailingResolverHelper())
        try:
            with self.assertLogs(level="WARNING") as log_context:
                windows_resource_file = (
                    test_extractor._OpenWindowsResourceFileByPathSpec(
                        TestFailingPathSpec()
                    )
                )

        finally:
            manager.DeregisterHelper(TestFailingResolverHelper())

        self.assertIsNone(windows_resource_file)
        self.assertIn("test open failure", log_context.output[-1])

    def testCollectSerializedPropertiesFromPropertyStore(self):
        """Tests the _CollectSerializedPropertiesFromPropertyStore function."""
        test_extractor = extractor.SerializedPropertyExtractor()

        fwps_store = pyfwps.store()
        fwps_store.copy_from_byte_stream(
            test_lib.CreatePropertyStore(_NAMED_FORMAT_IDENTIFIER, [("MyName", 5)])
        )
        properties = list(
            test_extractor._CollectSerializedPropertiesFromPropertyStore(fwps_store)
        )
        self.assertEqual(_GetIdentifiers(properties), ["MyName"])
        self.assertEqual(properties[0].format_identifier, _NAMED_FORMAT_IDENTIFIER)
        self.assertEqual(properties[0].value_type, 0x0013)

        fwps_store = pyfwps.store()
        fwps_store.copy_from_byte_stream(
            test_lib.CreatePropertyStore(_FORMAT_IDENTIFIER, [(2, 1), (14, 1)])
        )
        properties = list(
            test_extractor._CollectSerializedPropertiesFromPropertyStore(fwps_store)
        )
        self.assertEqual(_GetIdentifiers(properties), ["2", "14"])

    def testCollectSerializedPropertiesFromShellItem(self):
        """Tests the _CollectSerializedPropertiesFromShellItem function."""
        test_extractor = extractor.SerializedPropertyExtractor()

        fwsi_item = pyfwsi.item()
        fwsi_item.copy_from_byte_stream(_CreateShellItem(3))
        properties = list(
            test_extractor._CollectSerializedPropertiesFromShellItem(fwsi_item)
        )
        self.assertEqual(_GetIdentifiers(properties), ["3"])

        # Root folder shell item, without a property store.
        fwsi_item = pyfwsi.item()
        fwsi_item.copy_from_byte_stream(
            struct.pack("<HBB16s", 20, 0x1F, 0x50, bytes(16))
        )
        properties = list(
            test_extractor._CollectSerializedPropertiesFromShellItem(fwsi_item)
        )
        self.assertEqual(properties, [])

    def testCollectSerializedPropertiesFromLNK(self):
        """Tests the _CollectSerializedPropertiesFromLNK function."""
        test_extractor = extractor.SerializedPropertyExtractor()

        lnk_data = test_lib.CreateLNKFile(
            shell_item_list=_CreateShellItemList(3),
            property_store=_CreatePropertyStore(4),
        )
        for data, expected_identifiers in (
            (lnk_data, ["3", "4"]),
            (test_lib.CreateLNKFile(), []),
        ):
            lnk_file = pylnk.file()
            lnk_file.open_file_object(test_lib.TestFileObject(data))
            try:
                properties = list(
                    test_extractor._CollectSerializedPropertiesFromLNK(lnk_file)
                )
            finally:
                lnk_file.close()

            self.assertEqual(_GetIdentifiers(properties), expected_identifiers)

    def testCollectSerializedPropertiesFromLNKFile(self):
        """Tests the _CollectSerializedPropertiesFromLNKFile function."""
        test_extractor = extractor.SerializedPropertyExtractor()

        file_object = test_lib.TestFileObject(
            test_lib.CreateLNKFile(property_store=_CreatePropertyStore(4))
        )
        properties = list(
            test_extractor._CollectSerializedPropertiesFromLNKFile(
                file_object, ["", "a.lnk"]
            )
        )
        self.assertEqual(_GetIdentifiers(properties), ["4"])

        # Property store with a set size that exceeds the data.
        file_object = test_lib.TestFileObject(
            test_lib.CreateLNKFile(
                property_store=struct.pack("<I4s", 0x1000, b"1SPS") + bytes(16)
            )
        )
        with self.assertLogs(level="WARNING") as log_context:
            properties = list(
                test_extractor._CollectSerializedPropertiesFromLNKFile(
                    file_object, ["", "a.lnk"]
                )
            )

        self.assertEqual(properties, [])
        self.assertIn(
            "Unable to collect serialized properties from: \\a.lnk",
            log_context.output[0],
        )

    def testCollectSerializedPropertiesFromAutomaticDestinationsFile(self):
        """Tests _CollectSerializedPropertiesFromAutomaticDestinationsFile."""
        test_extractor = extractor.SerializedPropertyExtractor()
        collect_function = (
            test_extractor._CollectSerializedPropertiesFromAutomaticDestinationsFile
        )
        data = self._ReadTestFile(["9d1f905ce5044aee.automaticDestinations-ms"])

        properties = list(collect_function(test_lib.TestFileObject(data), ["", "a"]))
        self.assertEqual(
            [serialized_property.lookup_key for serialized_property in properties],
            ["{9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3}/7"] * 2,
        )

        # Change the format version of the DestList stream header to 9.
        dest_list_header = struct.pack("<II", 3, 2)
        self.assertEqual(data.count(dest_list_header), 1)
        damaged_data = data.replace(dest_list_header, struct.pack("<II", 9, 2))

        with self.assertLogs(level="WARNING") as log_context:
            properties = list(
                collect_function(test_lib.TestFileObject(damaged_data), ["", "a"])
            )

        self.assertEqual(properties, [])
        self.assertIn(
            "Unable to parse .automaticDestinations-ms file: \\a with error: "
            "Unsupported format version: 9",
            log_context.output[0],
        )

        # Damaged OLE compound file.
        damaged_data = bytes.fromhex("d0cf11e0a1b11ae1") + bytes(600)
        with self.assertLogs(level="WARNING") as log_context:
            properties = list(
                collect_function(test_lib.TestFileObject(damaged_data), ["", "a"])
            )

        self.assertEqual(properties, [])
        self.assertIn("Unable to open: \\a with error:", log_context.output[0])

    def testCollectSerializedPropertiesFromCustomDestinationsFile(self):
        """Tests _CollectSerializedPropertiesFromCustomDestinationsFile."""
        test_extractor = extractor.SerializedPropertyExtractor()

        lnk_data = test_lib.CreateLNKFile(property_store=_CreatePropertyStore(6))
        data = test_lib.CreateCustomDestinationsFile([lnk_data])
        properties = list(
            test_extractor._CollectSerializedPropertiesFromCustomDestinationsFile(
                test_lib.TestFileObject(data), ["", "a"]
            )
        )
        self.assertEqual(_GetIdentifiers(properties), ["6"])

        with self.assertLogs(level="WARNING") as log_context:
            properties = list(
                test_extractor._CollectSerializedPropertiesFromCustomDestinationsFile(
                    test_lib.TestFileObject(bytes(12)), ["", "a"]
                )
            )

        self.assertEqual(properties, [])
        self.assertIn(
            "Unable to parse .customDestinations-ms file: \\a with error:",
            log_context.output[0],
        )

    def testInKeyPaths(self):
        """Tests the _InKeyPaths function."""
        test_extractor = extractor.SerializedPropertyExtractor()
        key_paths = ["\\SOFTWARE\\A", "\\SOFTWARE\\B"]

        self.assertTrue(test_extractor._InKeyPaths("\\SOFTWARE\\B\\1", key_paths))
        self.assertFalse(test_extractor._InKeyPaths("\\SOFTWARE\\C", key_paths))
        self.assertFalse(test_extractor._InKeyPaths("\\SOFTWARE", key_paths))

    def _CollectFromREGF(self, root_key):
        """Collects the serialized properties from a REGF file without warnings.

        Args:
          root_key (tuple): root key, as used by CreateREGFFile.

        Returns:
          list[SerializedProperty]: serialized properties.
        """
        test_extractor = extractor.SerializedPropertyExtractor()
        file_object = test_lib.TestFileObject(test_lib.CreateREGFFile(root_key))

        with self.assertNoLogs(level="WARNING"):
            return list(
                test_extractor._CollectSerializedPropertiesFromREGFFile(
                    file_object, ["", "NTUSER.DAT"]
                )
            )

    def testCollectSerializedPropertiesFromREGFFileShellItems(self):
        """Tests collecting from keys with shell item (list) MRUs."""
        # BagMRU values contain a shell item.
        root_key = (
            "ROOT",
            [],
            [
                _CreateKeys(
                    ["Software", "Microsoft", "Windows", "Shell", "BagMRU"],
                    [("MRUListEx", bytes(4)), ("0", _CreateShellItem(10))],
                    sub_keys=[
                        (
                            "0",
                            [("MRUListEx", bytes(4)), ("1", _CreateShellItem(11))],
                            [],
                        )
                    ],
                )
            ],
        )
        properties = self._CollectFromREGF(root_key)
        self.assertEqual(_GetIdentifiers(properties), ["10", "11"])

        # Values that must be skipped contain data that would yield a property.
        skipped_names = [
            "MRUList",
            "MRUListEx",
            "NodeSlot",
            "NodeSlots",
            "ViewStream",
        ]
        values = [(name, _CreateShellItemList(99)) for name in skipped_names]
        values.append(("empty", b""))
        values.append(("0", _CreateShellItemList(12)))

        root_key = (
            "ROOT",
            [],
            [_CreateKeys(_EXPLORER_PATH + ["StreamMRU"], values)],
        )
        properties = self._CollectFromREGF(root_key)
        self.assertEqual(_GetIdentifiers(properties), ["12"])

    def testCollectSerializedPropertiesFromREGFFileStringAndShellItems(self):
        """Tests collecting from keys with string and shell item (list) MRUs."""
        string_data = "a.txt\0".encode("utf-16-le")

        root_key = (
            "ROOT",
            [],
            [
                _CreateKeys(
                    _EXPLORER_PATH + ["RecentDocs"],
                    [
                        ("MRUListEx", bytes(4)),
                        # Without shell item data.
                        ("0", string_data),
                        ("1", string_data + _CreateShellItem(13)),
                    ],
                )
            ],
        )
        properties = self._CollectFromREGF(root_key)
        self.assertEqual(_GetIdentifiers(properties), ["13"])

        root_key = (
            "ROOT",
            [],
            [
                _CreateKeys(
                    _EXPLORER_PATH + ["ComDlg32", "LastVisitedPidlMRU"],
                    [
                        ("MRUList", b"a\0"),
                        ("a", string_data + _CreateShellItemList(14)),
                    ],
                )
            ],
        )
        properties = self._CollectFromREGF(root_key)
        self.assertEqual(_GetIdentifiers(properties), ["14"])

    def testCollectSerializedPropertiesFromREGFFileOtherKeys(self):
        """Tests collecting from keys that are not supported."""
        # Unknown key with a MRU and a known key without a MRU.
        root_key = (
            "ROOT",
            [],
            [
                ("Other", [("MRUList", b"a\0"), ("a", _CreateShellItem(15))], []),
                _CreateKeys(
                    _EXPLORER_PATH + ["StreamMRU"],
                    [("0", _CreateShellItemList(16))],
                ),
            ],
        )
        self.assertEqual(self._CollectFromREGF(root_key), [])

    def testCollectSerializedPropertiesFromREGFFileTruncated(self):
        """Tests collecting from a truncated REGF file."""
        test_extractor = extractor.SerializedPropertyExtractor()

        # Only the file header, without the hive bins.
        data = test_lib.CreateREGFFile(("ROOT", [], []))[:4096]
        with self.assertLogs(level="WARNING") as log_context:
            properties = list(
                test_extractor._CollectSerializedPropertiesFromREGFFile(
                    test_lib.TestFileObject(data), ["", "NTUSER.DAT"]
                )
            )

        self.assertEqual(properties, [])
        self.assertIn(
            "Unable to collect serialized properties from: \\NTUSER.DAT",
            log_context.output[0],
        )

    def testCollectSerializedPropertiesFromREGFKey(self):
        """Tests that the key path is restored after an error in a sub key."""
        data = test_lib.CreateREGFFile(
            (
                "ROOT",
                [],
                [
                    _CreateKeys(
                        _EXPLORER_PATH + ["StreamMRU"],
                        # Shell item list with a truncated shell item.
                        [("MRUList", b"a\0"), ("a", b"\xff\x00\x00")],
                    )
                ],
            )
        )
        regf_file = pyregf.file()
        regf_file.open_file_object(test_lib.TestFileObject(data))

        test_extractor = extractor.SerializedPropertyExtractor()
        key_path_segments = [""]
        try:
            with self.assertRaises(OSError):
                list(
                    test_extractor._CollectSerializedPropertiesFromREGFKey(
                        key_path_segments, regf_file.get_root_key()
                    )
                )
        finally:
            regf_file.close()

        self.assertEqual(key_path_segments, [""])

    def testCollectSerializedProperties(self):
        """Tests the CollectSerializedProperties function."""
        lnk_data = test_lib.CreateLNKFile(property_store=_CreatePropertyStore(20))
        custom_destinations_data = test_lib.CreateCustomDestinationsFile(
            [test_lib.CreateLNKFile(property_store=_CreatePropertyStore(21))]
        )
        regf_data = test_lib.CreateREGFFile(
            (
                "ROOT",
                [],
                [
                    _CreateKeys(
                        _EXPLORER_PATH + ["StreamMRU"],
                        [("MRUList", b"a\0"), ("a", _CreateShellItemList(22))],
                    )
                ],
            )
        )
        test_files = [
            ("a.lnk", lnk_data),
            ("b.customDestinations-ms", custom_destinations_data),
            (
                "c.automaticDestinations-ms",
                self._ReadTestFile(["9d1f905ce5044aee.automaticDestinations-ms"]),
            ),
            ("d.dat", regf_data),
            ("e.txt", b"just some text"),
        ]
        file_entries = [
            (TestFileEntry(test_lib.TestFileObject(data)), ["", "Users", name])
            for name, data in test_files
        ]
        file_entries.append((TestFileEntry(None), ["", "no_data"]))

        test_extractor = TestSerializedPropertyExtractor(file_entries)
        properties = list(test_extractor.CollectSerializedProperties())

        results = [
            (serialized_property.origin, serialized_property.property_identifier)
            for serialized_property in properties
        ]
        self.assertEqual(
            results[:2],
            [
                ("\\Users\\a.lnk", "20"),
                ("\\Users\\b.customDestinations-ms", "21"),
            ],
        )
        self.assertEqual(
            [origin for origin, _ in results[2:-1]],
            ["\\Users\\c.automaticDestinations-ms"] * 2,
        )
        self.assertEqual(results[-1], ("\\Users\\d.dat", "22"))

    def testCollectSerializedPropertiesWithReadError(self):
        """Tests the CollectSerializedProperties function on a read error."""
        test_extractor = TestSerializedPropertyExtractor(
            [(TestFileEntry(test_lib.TestFailingFileObject(b"regf")), ["", "a"])]
        )

        with self.assertLogs(level="WARNING") as log_context:
            properties = list(test_extractor.CollectSerializedProperties())

        self.assertEqual(properties, [])
        self.assertIn("Unable to open: \\a with error:", log_context.output[0])


if __name__ == "__main__":
    unittest.main()
