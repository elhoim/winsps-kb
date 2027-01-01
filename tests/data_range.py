#!/usr/bin/env python3
"""Tests for the data range file-like object."""

import os
import unittest

from winspsrc import data_range

from tests import test_lib


class DataRangeTest(test_lib.BaseTestCase):
    """Data range file-like object tests."""

    def _CreateDataRange(self, data_offset=2, data_size=6):
        """Creates a data range over the data: 0123456789.

        Args:
          data_offset (Optional[int]): offset of the data.
          data_size (Optional[int]): size of the data.

        Returns:
          DataRange: data range.
        """
        file_object = test_lib.TestFileObject(b"0123456789")
        return data_range.DataRange(
            file_object, data_offset=data_offset, data_size=data_size
        )

    def testRead(self):
        """Tests the read function."""
        test_range = self._CreateDataRange()

        self.assertEqual(test_range.read(2), b"23")
        self.assertEqual(test_range.tell(), 2)
        self.assertEqual(test_range.read(100), b"4567")
        self.assertEqual(test_range.tell(), 6)
        self.assertEqual(test_range.read(1), b"")

        # One byte more than the size of the data range.
        test_range = self._CreateDataRange()
        self.assertEqual(test_range.read(7), b"234567")

        test_range = self._CreateDataRange()
        self.assertEqual(test_range.read(), b"234567")

        test_range.seek(4)
        self.assertEqual(test_range.read(), b"67")

        test_range = self._CreateDataRange(data_offset=-1)
        with self.assertRaisesRegex(OSError, "Invalid data offset: -1"):
            test_range.read()

        test_range = self._CreateDataRange(data_size=-1)
        with self.assertRaisesRegex(OSError, "Invalid data size: -1"):
            test_range.read()

    def testSeek(self):
        """Tests the seek function."""
        test_range = self._CreateDataRange()

        test_range.seek(3)
        self.assertEqual(test_range.get_offset(), 3)

        test_range.seek(2, os.SEEK_CUR)
        self.assertEqual(test_range.get_offset(), 5)

        test_range.seek(-4, os.SEEK_END)
        self.assertEqual(test_range.get_offset(), 2)

        test_range.seek(0)
        self.assertEqual(test_range.get_offset(), 0)

        with self.assertRaisesRegex(OSError, "Unsupported whence"):
            test_range.seek(1, 5)

        with self.assertRaisesRegex(OSError, "less than zero"):
            test_range.seek(-1)

        self.assertEqual(test_range.get_offset(), 0)

        test_range = self._CreateDataRange(data_size=-1)
        with self.assertRaisesRegex(OSError, "Invalid data size: -1"):
            test_range.seek(0)

    def testGetSizeAndSeekable(self):
        """Tests the get_size and seekable functions."""
        test_range = self._CreateDataRange()

        self.assertEqual(test_range.get_size(), 6)
        self.assertTrue(test_range.seekable())


if __name__ == "__main__":
    unittest.main()
