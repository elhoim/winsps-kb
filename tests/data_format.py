#!/usr/bin/env python3
"""Tests for the binary data format."""

import unittest

from dtfabric import errors as dtfabric_errors
from dtfabric.runtime import fabric as dtfabric_fabric

from winspsrc import data_format
from winspsrc import errors

from tests import test_lib


class TestBinaryDataFile(data_format.BinaryDataFile):
    """Binary data file for testing.

    Attributes:
      read_file_objects (list[file]): file-like objects passed to ReadFileObject.
    """

    _FABRIC = dtfabric_fabric.DataTypeFabric(yaml_definition=b"""\
name: uint32
type: integer
attributes:
  format: unsigned
  size: 4
  units: bytes
---
name: signature_structure
type: structure
attributes:
  byte_order: little-endian
members:
- name: signature
  data_type: uint32
  value: 1
""")

    def __init__(self):
        """Initializes a binary data file."""
        super().__init__()
        self.read_file_objects = []

    def ReadFileObject(self, file_object):
        """Reads binary data from a file-like object.

        Args:
          file_object (file): file-like object.
        """
        self.read_file_objects.append(file_object)


class TestTooSmallDataTypeMap:
    """Data type map that never has enough data."""

    # pylint: disable=invalid-name,unused-argument

    def GetSizeHint(self, context=None):
        """Retrieves a hint about the size.

        Args:
          context (Optional[DataTypeMapContext]): data type map context.

        Returns:
          int: size, which is always 4.
        """
        return 4

    def MapByteStream(self, byte_stream, context=None):
        """Maps the data type on a byte stream.

        Args:
          byte_stream (bytes): byte stream.
          context (Optional[DataTypeMapContext]): data type map context.

        Raises:
          ByteStreamTooSmallError: always.
        """
        raise dtfabric_errors.ByteStreamTooSmallError("too small")


class BinaryDataFileTest(test_lib.BaseTestCase):
    """Binary data file tests."""

    # pylint: disable=protected-access

    def testGetDataTypeMap(self):
        """Tests the _GetDataTypeMap function."""
        test_file = TestBinaryDataFile()

        data_type_map = test_file._GetDataTypeMap("uint32")
        self.assertEqual(data_type_map.name, "uint32")
        self.assertIs(test_file._GetDataTypeMap("uint32"), data_type_map)

        test_file = data_format.BinaryDataFile()
        with self.assertRaisesRegex(RuntimeError, "Missing _FABRIC value"):
            test_file._GetDataTypeMap("uint32")

    def testReadData(self):
        """Tests the _ReadData function."""
        test_file = TestBinaryDataFile()
        file_object = test_lib.TestFileObject(b"0123456789")

        data = test_file._ReadData(file_object, 2, 4, "test")
        self.assertEqual(data, b"2345")

        with self.assertRaisesRegex(ValueError, "Missing file-like object"):
            test_file._ReadData(None, 0, 4, "test")

        expected_message = (
            r"Unable to read test data at offset: 8 \(0x00000008\) with error: "
            r"missing data \(read: 2, requested: 4\)"
        )
        with self.assertRaisesRegex(errors.ParseError, expected_message):
            test_file._ReadData(file_object, 8, 4, "test")

        with self.assertRaisesRegex(errors.ParseError, "test read failure"):
            test_file._ReadData(test_lib.TestFailingFileObject(), 0, 4, "test")

    def testReadStructureFromFileObject(self):
        """Tests the _ReadStructureFromFileObject function."""
        test_file = TestBinaryDataFile()
        data_type_map = test_file._GetDataTypeMap("signature_structure")
        file_object = test_lib.TestFileObject(b"\xff\x01\x00\x00\x00\x02\x00\x00\x00")

        structure, data_size = test_file._ReadStructureFromFileObject(
            file_object, 1, data_type_map, "test"
        )
        self.assertEqual(structure.signature, 1)
        self.assertEqual(data_size, 4)

        with self.assertRaisesRegex(errors.ParseError, "Unable to map test data"):
            test_file._ReadStructureFromFileObject(
                file_object, 5, data_type_map, "test"
            )

        with self.assertRaisesRegex(
            errors.ParseError, r"Unable to read test at offset: 1 \(0x00000001\)"
        ):
            test_file._ReadStructureFromFileObject(
                file_object, 1, TestTooSmallDataTypeMap(), "test"
            )

    def testReadDefinitionFile(self):
        """Tests the ReadDefinitionFile function."""
        fabric = data_format.BinaryDataFile.ReadDefinitionFile("jump_list.yaml")
        data_type_map = fabric.CreateDataTypeMap("custom_file_header")
        self.assertEqual(data_type_map.GetSizeHint(), 12)

        self.assertIsNone(data_format.BinaryDataFile.ReadDefinitionFile(None))

    def testOpenAndClose(self):
        """Tests the Open and Close functions."""
        test_file = TestBinaryDataFile()
        file_object = test_lib.TestFileObject(b"data")

        with self.assertRaisesRegex(OSError, "File not opened"):
            test_file.Close()

        test_file.Open(file_object)
        self.assertEqual(test_file._file_size, 4)

        with self.assertRaisesRegex(OSError, "File already opened"):
            test_file.Open(file_object)

        self.assertEqual(test_file.read_file_objects, [file_object])

        test_file.Close()
        self.assertIsNone(test_file._file_object)
        self.assertEqual(test_file._file_size, 0)


if __name__ == "__main__":
    unittest.main()
