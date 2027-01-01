"""Shared test case."""

import contextlib
import io
import logging
import os
import runpy
import shutil
import struct
import sys
import tempfile
import unittest
import uuid

import winspsrc

# The path to top of the winsps-kb source tree.
PROJECT_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# The paths below are all derived from the project path directory.
# They are enumerated explicitly here so that they can be overwritten for
# compatibility with different build systems.
TEST_DATA_PATH = os.path.join(PROJECT_PATH, "test_data")

LNK_CLASS_IDENTIFIER = uuid.UUID("00021401-0000-0000-c000-000000000046").bytes_le


class BaseTestCase(unittest.TestCase):
    """The base test case."""

    # Show full diff results, part of TestCase so does not follow our naming
    # conventions.
    maxDiff = None

    def _GetTestFilePath(self, path_segments):
        """Retrieves the path of a test file in the test data directory.

        Args:
          path_segments (list[str]): path segments inside the test data directory.

        Returns:
          str: path of the test file.
        """
        # Note that we need to pass the individual path segments to os.path.join
        # and not a list.
        return os.path.join(TEST_DATA_PATH, *path_segments)

    def _ReadTestFile(self, path_segments):
        """Reads a test file, where the test is skipped if it does not exist.

        Args:
          path_segments (list[str]): path segments inside the test data directory.

        Returns:
          bytes: content of the test file.

        Raises:
          SkipTest: if the path does not exist and the test should be skipped.
        """
        test_file_path = self._GetTestFilePath(path_segments)
        self._SkipIfPathNotExists(test_file_path)

        with open(test_file_path, "rb") as file_object:
            return file_object.read()

    def _SkipIfPathNotExists(self, path):
        """Skips the test if the path does not exist.

        Args:
          path (str): path of a test file.

        Raises:
          SkipTest: if the path does not exist and the test should be skipped.
        """
        if not os.path.exists(path):
            filename = os.path.basename(path)
            raise unittest.SkipTest(f"missing test file: {filename:s}")


class TempDirectory:
    """Class that implements a temporary directory."""

    def __init__(self):
        """Initializes a temporary directory."""
        super().__init__()
        self.name = ""

    def __enter__(self):
        """Make this work with the 'with' statement."""
        self.name = tempfile.mkdtemp()
        return self.name

    def __exit__(self, unused_type, unused_value, unused_traceback):
        """Make this work with the 'with' statement."""
        shutil.rmtree(self.name, True)


class TestDefinitionsDirectory(TempDirectory):
    """Temporary directory with property definitions that are used by the scripts.

    Within the context the scripts read, and write, the definitions files in this
    directory instead of those of the winspsrc package.
    """

    _FILENAMES = (
        "defined_properties.yaml",
        "observed_properties.yaml",
        "third_party_properties.yaml",
    )

    def __init__(self, definitions):
        """Initializes a temporary directory with property definitions.

        Args:
          definitions (dict[str, str]): YAML property definitions per filename,
              where files that are not specified are empty.
        """
        super().__init__()
        self._definitions = definitions
        self._original_path = None

    def __enter__(self):
        """Make this work with the 'with' statement."""
        super().__enter__()

        data_path = os.path.join(self.name, "data")
        os.mkdir(data_path)
        for filename in self._FILENAMES:
            data = self._definitions.get(filename, "")
            WriteFile(os.path.join(data_path, filename), data)

        self._original_path = winspsrc.__file__
        winspsrc.__file__ = os.path.join(self.name, "__init__.py")
        return self.name

    def __exit__(self, exception_type, value, traceback):
        """Make this work with the 'with' statement."""
        winspsrc.__file__ = self._original_path
        super().__exit__(exception_type, value, traceback)


class TestFileObject(io.BytesIO):
    """In-memory file-like object with a get_size method."""

    # pylint: disable=invalid-name

    def get_size(self):
        """Retrieves the size of the file-like object.

        Returns:
          int: size.
        """
        return len(self.getvalue())


class TestFailingFileObject(TestFileObject):
    """In-memory file-like object of which read fails."""

    def read(self, *unused_arguments):
        """Fails to read.

        Raises:
          OSError: always.
        """
        raise OSError("test read failure")


def RunMain(main_function, arguments):
    """Runs the Main function of a script.

    The command line arguments, the environment variables and the configuration of
    the root logger are restored afterwards.

    Args:
      main_function (function): Main function of the script.
      arguments (list[str]): command line arguments.

    Returns:
      tuple[int, str, str]: exit code, standard output and log output.
    """
    root_logger = logging.getLogger()
    handlers = list(root_logger.handlers)
    level = root_logger.level
    argv = sys.argv

    # The help text of argparse depends on the width and colors of the terminal.
    test_environment = {"COLUMNS": "80", "PYTHON_COLORS": "0"}
    environment = {name: os.environ.get(name) for name in test_environment}

    output = io.StringIO()
    log_output = io.StringIO()
    root_logger.handlers = [logging.StreamHandler(log_output)]
    root_logger.setLevel(logging.INFO)
    sys.argv = ["script.py"] + arguments
    os.environ.update(test_environment)
    try:
        with contextlib.redirect_stdout(output):
            exit_code = main_function()

    finally:
        for name, value in environment.items():
            if value is None:
                del os.environ[name]
            else:
                os.environ[name] = value

        sys.argv = argv
        root_logger.handlers = handlers
        root_logger.setLevel(level)

    return exit_code, output.getvalue(), log_output.getvalue()


def RunScript(path, arguments):
    """Runs a script as the main program.

    Args:
      path (str): path of the script.
      arguments (list[str]): command line arguments.

    Returns:
      tuple[int, str, str]: exit code, standard output and log output.
    """

    def _Main():
        """Runs the script.

        Returns:
          int: exit code or None if the script did not exit.
        """
        try:
            runpy.run_path(path, run_name="__main__")

        except SystemExit as exception:
            return exception.code

        return None

    return RunMain(_Main, arguments)


def WriteFile(path, data):
    """Writes data to a file.

    Args:
      path (str): path of the file.
      data (object): data as bytes or str, where a string is written as UTF-8.
    """
    if isinstance(data, str):
        data = data.encode("utf-8")

    with open(path, "wb") as file_object:
        file_object.write(data)


def ReadTextFile(path, newline=None):
    """Reads a text file.

    Args:
      path (str): path of the file.
      newline (Optional[str]): newline mode, where None represents universal
          newlines and an empty string no newline translation.

    Returns:
      str: content of the file.
    """
    with open(path, "r", encoding="utf-8", newline=newline) as file_object:
        return file_object.read()


def CreatePropertyStore(format_identifier, properties):
    """Creates a serialized property store with a single property set.

    Args:
      format_identifier (str): format identifier of the property set.
      properties (list[tuple[int|str, int]]): identifier or name and 32-bit
          unsigned integer value of every property. Names are only supported by
          the property set d5cdd505-2e9c-101b-9397-08002b2cf9ae.

    Returns:
      bytes: serialized property store.
    """
    records = []
    for identifier, value in properties:
        # Value type VT_UI4, padding and value.
        typed_value = struct.pack("<HHI", 0x0013, 0, value)
        if isinstance(identifier, str):
            name = f"{identifier:s}\0".encode("utf-16-le")
            record = struct.pack("<IB", len(name), 0) + name + typed_value
        else:
            record = struct.pack("<IB", identifier, 0) + typed_value

        records.append(struct.pack("<I", 4 + len(record)) + record)

    property_set = b"".join(
        [b"1SPS", uuid.UUID(format_identifier).bytes_le] + records + [b"\0" * 4]
    )
    return struct.pack("<I", 4 + len(property_set)) + property_set + b"\0" * 4


def CreateShellItem(property_store):
    """Creates a users property view shell item.

    Args:
      property_store (bytes): serialized property store.

    Returns:
      bytes: shell item.
    """
    # Signature, property store size, identifier size and property store.
    view_data = struct.pack("<IHH", 0x23FEBBEE, len(property_store), 0)
    view_data += property_store

    # Class type, unknown and view data size.
    item_data = struct.pack("<BBH", 0, 0, len(view_data)) + view_data + b"\0\0"
    return struct.pack("<H", 2 + len(item_data)) + item_data


def CreateShellItemList(shell_items):
    """Creates a shell item list.

    Args:
      shell_items (list[bytes]): shell items.

    Returns:
      bytes: shell item list.
    """
    return b"".join(shell_items) + b"\0\0"


def CreateLNKFile(shell_item_list=None, property_store=None):
    """Creates a Windows Shortcut (LNK) file.

    Args:
      shell_item_list (Optional[bytes]): link target identifier list.
      property_store (Optional[bytes]): serialized property store, which is
          stored in a property store data block.

    Returns:
      bytes: Windows Shortcut (LNK) file.
    """
    # Data flags: IsUnicode and optionally HasTargetIdList.
    data_flags = 0x00000080
    if shell_item_list:
        data_flags |= 0x00000001

    data = [
        struct.pack("<I", 0x4C),
        LNK_CLASS_IDENTIFIER,
        struct.pack("<II", data_flags, 0x20),
        # Timestamps, file size, icon index, show window value, hot key and
        # reserved values.
        bytes(24),
        struct.pack("<IIIHHII", 0, 0, 1, 0, 0, 0, 0),
    ]
    if shell_item_list:
        data.append(struct.pack("<H", len(shell_item_list)) + shell_item_list)

    if property_store:
        block_header = struct.pack("<II", 8 + len(property_store), 0xA0000009)
        data.append(block_header + property_store)

    # Terminal data block.
    data.append(bytes(4))
    return b"".join(data)


def CreateCustomDestinationsFile(lnk_files):
    """Creates a Custom Destinations Jump List (.customDestinations-ms) file.

    Args:
      lnk_files (list[bytes]): Windows Shortcut (LNK) files, which are stored in
          a single category.

    Returns:
      bytes: Custom Destinations Jump List file.
    """
    # Format version, number of categories, unknown, category type (tasks) and
    # number of entries.
    data = [struct.pack("<IIIII", 2, 1, 0, 2, len(lnk_files))]
    for lnk_file in lnk_files:
        data.extend([LNK_CLASS_IDENTIFIER, lnk_file])

    data.append(b"\xab\xfb\xbf\xba")
    return b"".join(data)


def CreateREGFFile(root_key):
    """Creates a Windows NT Registry File (REGF).

    A key is defined as a tuple of: name (str), values (list[tuple[str, bytes]])
    and sub keys (list[tuple]). All values are of type REG_BINARY.

    Args:
      root_key (tuple): root key.

    Returns:
      bytes: Windows NT Registry File.
    """
    cells = bytearray()
    not_set = 0xFFFFFFFF

    def AddCell(payload):
        """Adds a cell.

        Args:
          payload (bytes): cell data.

        Returns:
          int: offset of the cell relative to the hive bins.
        """
        offset = 32 + len(cells)
        size = (4 + len(payload) + 7) & ~7
        cells.extend(struct.pack("<i", -size) + payload)
        cells.extend(bytes(size - 4 - len(payload)))
        return offset

    def AddKey(key, flags):
        """Adds a key, including its values and sub keys.

        Args:
          key (tuple): key.
          flags (int): key flags.

        Returns:
          int: offset of the key cell relative to the hive bins.
        """
        name, values, sub_keys = key

        sub_key_list_offset = not_set
        if sub_keys:
            offsets = [AddKey(sub_key, 0x0020) for sub_key in sub_keys]
            sub_key_list_offset = AddCell(
                struct.pack(f"<2sH{len(offsets):d}I", b"li", len(offsets), *offsets)
            )

        value_offsets = []
        for value_name, value_data in values:
            data_offset = AddCell(value_data) if value_data else not_set
            encoded_name = value_name.encode("ascii")
            value_header = struct.pack(
                "<2sHIIIHH",
                b"vk",
                len(encoded_name),
                len(value_data),
                data_offset,
                3,
                1,
                0,
            )
            value_offsets.append(AddCell(value_header + encoded_name))

        value_list_offset = not_set
        if value_offsets:
            value_list_offset = AddCell(
                struct.pack(f"<{len(value_offsets):d}I", *value_offsets)
            )

        encoded_name = name.encode("ascii")
        key_header = struct.pack(
            "<2sHQ15IHH",
            b"nk",
            flags,
            0,
            0,
            0,
            len(sub_keys),
            0,
            sub_key_list_offset,
            not_set,
            len(value_offsets),
            value_list_offset,
            not_set,
            not_set,
            0,
            0,
            0,
            0,
            0,
            len(encoded_name),
            0,
        )
        return AddCell(key_header + encoded_name)

    # Key flags: root key, cannot be deleted and name is an ASCII string.
    root_key_offset = AddKey(root_key, 0x002C)

    hive_bins_size = (32 + len(cells) + 4095) & ~4095
    free_size = hive_bins_size - 32 - len(cells)
    if free_size:
        cells.extend(struct.pack("<i", free_size) + bytes(free_size - 4))

    hive_bin = struct.pack("<4sII20x", b"hbin", 0, hive_bins_size) + bytes(cells)

    file_header = struct.pack(
        "<4sIIQIIIIIII",
        b"regf",
        1,
        1,
        0,
        1,
        5,
        0,
        1,
        root_key_offset,
        hive_bins_size,
        1,
    ).ljust(508, b"\0")

    checksum = 0
    for (value_32bit,) in struct.iter_unpack("<I", file_header):
        checksum ^= value_32bit

    file_header += struct.pack("<I", checksum)
    return file_header.ljust(4096, b"\0") + hive_bin
