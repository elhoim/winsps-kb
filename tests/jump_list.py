"""Tests for Windows Jump List files:
* .automaticDestinations-ms
* .customDestinations-ms
"""

import io
import struct
import unittest

import pyolecf

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import resolver as path_spec_resolver

from winspsrc import errors
from winspsrc import jump_list

from tests import test_lib


class TestOLECFItem(io.BytesIO):
    """OLECF item for testing.

    Attributes:
      name (str): name.
      sub_items (dict[str, TestOLECFItem]): sub items per name.
    """

    def __init__(self, name, data=b"", sub_items=None):
        """Initializes an OLECF item.

        Args:
          name (str): name.
          data (Optional[bytes]): data of the stream.
          sub_items (Optional[dict[str, TestOLECFItem]]): sub items per name.
        """
        super().__init__(data)
        self.name = name
        self.sub_items = sub_items or {}

    # pylint: disable=invalid-name

    @property
    def size(self):
        """int: size of the data."""
        return len(self.getvalue())

    def get_offset(self):
        """Retrieves the current offset.

        Returns:
          int: offset.
        """
        return self.tell()

    def get_size(self):
        """Retrieves the size.

        Returns:
          int: size.
        """
        return self.size

    def get_sub_item_by_name(self, name):
        """Retrieves a sub item by name.

        Args:
          name (str): name.

        Returns:
          TestOLECFItem: sub item or None.
        """
        return self.sub_items.get(name)


def _CreateDestListHeader(format_version):
    """Creates a DestList stream header.

    Args:
      format_version (int): format version.

    Returns:
      bytes: DestList stream header.
    """
    # Format version, number of entries, number of pinned entries, unknown1, last
    # entry number, unknown2, last revision number and unknown3.
    return struct.pack("<IIIfIIII", format_version, 2, 0, 0, 2, 0, 2, 0)


def _CreateDestListEntry(format_version, path):
    """Creates a DestList stream entry.

    Args:
      format_version (int): format version.
      path (str): path.

    Returns:
      bytes: DestList stream entry.
    """
    # Unknown1, 4 UUIDs, hostname, entry number, unknown2, unknown3, last
    # modification time and pin status.
    data = bytes(8 + 64 + 16) + struct.pack("<IIfQi", 1, 0, 0, 0, -1)
    if format_version >= 2:
        data += struct.pack("<iIQ", -1, 0, 0)

    data += struct.pack("<H", len(path)) + path.encode("utf-16-le")
    if format_version >= 2:
        data += bytes(4)

    return data


class AutomaticDestinationsFileTest(test_lib.BaseTestCase):
    """Automatic Destinations Jump List file tests."""

    # pylint: disable=protected-access

    def testReadDestList(self):
        """Tests the _ReadDestList function."""
        test_file_path = self._GetTestFilePath(
            ["1b4dd67f29cb1962.automaticDestinations-ms"]
        )
        self._SkipIfPathNotExists(test_file_path)

        test_file = jump_list.AutomaticDestinationsFile()

        with open(test_file_path, "rb") as file_object:
            olecf_file = pyolecf.file()
            olecf_file.open_file_object(file_object)

            try:
                test_file._ReadDestList(olecf_file.root_item)

            finally:
                olecf_file.close()

    def testFormatIntegerAsPathSize(self):
        """Tests the _FormatIntegerAsPathSize function."""
        test_file = jump_list.AutomaticDestinationsFile()

        path_size = test_file._FormatIntegerAsPathSize(5)
        self.assertEqual(path_size, "5 characters (10 bytes)")

    def testReadDestListErrors(self):
        """Tests the _ReadDestList function with missing items."""
        test_file = jump_list.AutomaticDestinationsFile()

        with self.assertRaisesRegex(errors.ParseError, "Missing OLECF root item"):
            test_file._ReadDestList(None)

        with self.assertRaisesRegex(errors.ParseError, "Missing DestList stream"):
            test_file._ReadDestList(TestOLECFItem("Root Entry"))

    def testReadDestListWithEntries(self):
        """Tests the _ReadDestList function with format version 1 and 2."""
        for format_version in (1, 2):
            data = _CreateDestListHeader(format_version)
            data += _CreateDestListEntry(format_version, "C:\\a")
            data += _CreateDestListEntry(format_version, "C:\\bb")
            dest_list = TestOLECFItem("DestList", data=data)
            root_item = TestOLECFItem("Root Entry", sub_items={"DestList": dest_list})

            test_file = jump_list.AutomaticDestinationsFile()
            test_file._ReadDestList(root_item)

            self.assertEqual(test_file._format_version, format_version)
            self.assertEqual(dest_list.tell(), len(data))

        # An empty Jump List has a DestList stream of size 0.
        dest_list = TestOLECFItem("DestList")
        root_item = TestOLECFItem("Root Entry", sub_items={"DestList": dest_list})

        test_file = jump_list.AutomaticDestinationsFile()
        test_file._ReadDestList(root_item)
        self.assertIsNone(test_file._format_version)

        # Truncated entry.
        data = _CreateDestListHeader(1) + _CreateDestListEntry(1, "C:\\a")[:-2]
        dest_list = TestOLECFItem("DestList", data=data)
        root_item = TestOLECFItem("Root Entry", sub_items={"DestList": dest_list})

        with self.assertRaisesRegex(errors.ParseError, "dest list entry v1"):
            test_file._ReadDestList(root_item)

    def testReadDestListEntry(self):
        """Tests the _ReadDestListEntry function."""
        test_file = jump_list.AutomaticDestinationsFile()

        for format_version, expected_size in ((1, 122), (3, 142)):
            test_file._format_version = format_version
            olecf_item = TestOLECFItem(
                "DestList", data=_CreateDestListEntry(format_version, "C:\\a")
            )
            entry_size = test_file._ReadDestListEntry(olecf_item, 0)
            self.assertEqual(entry_size, expected_size)

    def testReadDestListHeader(self):
        """Tests the _ReadDestListHeader function."""
        for format_version in (1, 2, 3, 4):
            test_file = jump_list.AutomaticDestinationsFile()
            olecf_item = TestOLECFItem(
                "DestList", data=_CreateDestListHeader(format_version)
            )
            test_file._ReadDestListHeader(olecf_item)
            self.assertEqual(test_file._format_version, format_version)

        for format_version in (0, 5):
            test_file = jump_list.AutomaticDestinationsFile()
            olecf_item = TestOLECFItem(
                "DestList", data=_CreateDestListHeader(format_version)
            )
            with self.assertRaisesRegex(
                errors.ParseError, f"Unsupported format version: {format_version:d}"
            ):
                test_file._ReadDestListHeader(olecf_item)

            self.assertIsNone(test_file._format_version)

    def testGetJumpListEntriesOnV1File(self):
        """Tests the GetJumpListEntries function on a format version 1 file."""
        test_file_path = self._GetTestFilePath(
            ["1b4dd67f29cb1962.automaticDestinations-ms"]
        )
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        file_object = path_spec_resolver.Resolver.OpenFileObject(path_spec)

        test_file = jump_list.AutomaticDestinationsFile()
        test_file.Open(file_object)

        try:
            jump_list_entries = list(test_file.GetJumpListEntries())
        finally:
            test_file.Close()

        self.assertEqual(len(jump_list_entries), 11)

    def testGetJumpListEntriesOnV3File(self):
        """Tests the GetJumpListEntries function on a format version 3 file."""
        test_file_path = self._GetTestFilePath(
            ["9d1f905ce5044aee.automaticDestinations-ms"]
        )
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        file_object = path_spec_resolver.Resolver.OpenFileObject(path_spec)

        test_file = jump_list.AutomaticDestinationsFile()
        test_file.Open(file_object)

        try:
            jump_list_entries = list(test_file.GetJumpListEntries())
        finally:
            test_file.Close()

        self.assertEqual(len(jump_list_entries), 2)


class CustomDestinationsFileTest(test_lib.BaseTestCase):
    """Custom Destinations Jump List file tests."""

    # pylint: disable=protected-access

    # TODO: add tests for _ReadFileFooter.

    _FOOTER = b"\xab\xfb\xbf\xba"

    def _CreateFile(self, categories):
        """Creates custom destinations file data.

        Args:
          categories (list[bytes]): category data including footer.

        Returns:
          bytes: file data.
        """
        header = struct.pack("<III", 2, len(categories), 0)
        return header + b"".join(categories)

    def _OpenFile(self, data):
        """Opens custom destinations file data.

        Args:
          data (bytes): file data.

        Returns:
          list[JumpListEntry]: jump list entries.
        """
        test_file = jump_list.CustomDestinationsFile()
        test_file.Open(test_lib.TestFileObject(data))
        try:
            return list(test_file.GetJumpListEntries())
        finally:
            test_file.Close()

    def testReadFileHeader(self):
        """Tests the _ReadFileHeader function."""
        test_file = jump_list.CustomDestinationsFile()

        file_object = test_lib.TestFileObject(struct.pack("<III", 2, 3, 0))
        file_header, bytes_read = test_file._ReadFileHeader(file_object)
        self.assertEqual(file_header.number_of_categories, 3)
        self.assertEqual(bytes_read, 12)

        file_object = test_lib.TestFileObject(struct.pack("<III", 1, 3, 0))
        with self.assertRaisesRegex(errors.ParseError, "file header"):
            test_file._ReadFileHeader(file_object)

    def testReadCategoryHeader(self):
        """Tests the _ReadCategoryHeader function."""
        test_file = jump_list.CustomDestinationsFile()

        # Custom category with the name "ab" and 5 entries.
        data = struct.pack("<IH4sI", 0, 2, "ab".encode("utf-16-le"), 5)
        category_header, bytes_read = test_file._ReadCategoryHeader(
            test_lib.TestFileObject(data), 0
        )
        self.assertEqual(category_header.number_of_entries, 5)
        self.assertEqual(bytes_read, 14)

        # Known category.
        data = struct.pack("<II", 1, 2)
        category_header, bytes_read = test_file._ReadCategoryHeader(
            test_lib.TestFileObject(data), 0
        )
        self.assertFalse(hasattr(category_header, "number_of_entries"))
        self.assertEqual(bytes_read, 8)

        with self.assertRaisesRegex(errors.ParseError, "category header"):
            test_file._ReadCategoryHeader(
                test_lib.TestFileObject(struct.pack("<II", 3, 0)), 0
            )

    def testReadFileObject(self):
        """Tests the ReadFileObject function."""
        lnk_data = test_lib.CreateLNKFile()
        entries = self._OpenFile(
            test_lib.CreateCustomDestinationsFile([lnk_data, lnk_data])
        )
        # The first LNK file starts after the file header, category header and
        # class identifier.
        second_offset = 36 + len(lnk_data) + 16
        self.assertEqual(
            [entry.identifier for entry in entries],
            ["0x00000024", f"0x{second_offset:08x}"],
        )

        # A known category, which has no entries, followed by a tasks category.
        data = self._CreateFile(
            [
                struct.pack("<II", 1, 2) + self._FOOTER,
                struct.pack("<II", 2, 1) + test_lib.LNK_CLASS_IDENTIFIER + lnk_data,
            ]
        )
        entries = self._OpenFile(data + self._FOOTER)
        self.assertEqual([entry.identifier for entry in entries], ["0x00000030"])

    def testReadFileObjectErrors(self):
        """Tests the ReadFileObject function with invalid data."""
        category = struct.pack("<II", 2, 0) + b"XXXX"
        with self.assertRaisesRegex(
            errors.ParseError, "Invalid footer signature at offset: 0x00000014"
        ):
            self._OpenFile(self._CreateFile([category]))

        category = struct.pack("<II", 2, 1) + bytes(16) + self._FOOTER
        with self.assertRaisesRegex(
            errors.ParseError, "Unsupported entry: 0 at offset: 0x00000014"
        ):
            self._OpenFile(self._CreateFile([category]))

        # Truncated after the category header.
        with self.assertRaisesRegex(
            errors.ParseError, "Unable to read category footer data at offset: 20"
        ):
            self._OpenFile(self._CreateFile([struct.pack("<II", 2, 1)]))

        # The file size claims more data than can be read.
        data = self._CreateFile([struct.pack("<II", 2, 1)])
        file_object = test_lib.TestFileObject(data)
        file_object.get_size = lambda: len(data) + 16

        test_file = jump_list.CustomDestinationsFile()
        with self.assertRaisesRegex(
            errors.ParseError, r"Unable to parse entry: 0\s+at offset: 0x00000014"
        ):
            test_file.Open(file_object)

    def testGetJumpListEntries(self):
        """Tests the GetJumpListEntries function."""
        # typos:disable
        test_file_path = self._GetTestFilePath(
            ["5afe4de1b92fc382.customDestinations-ms"]
        )
        # typos:enable
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        file_object = path_spec_resolver.Resolver.OpenFileObject(path_spec)

        test_file = jump_list.CustomDestinationsFile()
        test_file.Open(file_object)

        try:
            jump_list_entries = list(test_file.GetJumpListEntries())
        finally:
            test_file.Close()

        self.assertEqual(len(jump_list_entries), 9)


if __name__ == "__main__":
    unittest.main()
