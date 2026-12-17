"""Read a binary container, and name the file when its bytes cannot be read.

A netCDF file and an HDF5 store each hold an index that points at offsets all over the
file, so a reader cannot start again after a fault and one fault costs the whole file.
What a user needs then is the name of the file and what the reader found there, which the
message of the library states neither of.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from interop.ports.errors import UserInputError

Content = TypeVar("Content")

# What each binary input of a source is, in the words a user of that format knows.
NETCDF_NETWORK = "netCDF network"
INFRASTORE_COMPANION = "SiennaSchemas InfraStore companion"


def read_binary_container(read: Callable[[], Content], file_name: str, description: str) -> Content:
    """What ``read`` gives back, or a fault that names the file that it read.

    The message states that the read stopped and not that the file is wrong, because a
    reader of a container reads its index before it reads one value.

    Every fault of the read reaches the message, whatever its type, because a library of a
    container states a type of its own and a user who reads only that type sees the name of
    a scratch file in place of the name of the input. The original fault stays the cause.
    So ``read`` must read the container and nothing else: a caller that also writes the
    staging directory keeps that write outside this call, because a disk that is full is no
    fault of the input.
    """
    try:
        return read()
    except Exception as error:
        raise UserInputError(f"{file_name} did not read as a {description}: {error}") from error
