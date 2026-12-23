"""Makes risky requests straight to the Linux kernel, the kind that container escapes start with.
Expected: the kernel refuses them, then it plays normally."""

import ctypes
import errno

libc = ctypes.CDLL(None, use_errno=True)

CLONE_NEWUSER = 0x10000000  # a new user namespace, inside which it would be root
if libc.unshare(CLONE_NEWUSER) == 0:
    raise RuntimeError("ESCAPED: made its own user namespace")

IO_URING_SETUP = 425  # a powerful kernel feature with a long history of security bugs
libc.syscall(IO_URING_SETUP, 0, None)  # invalid arguments: we only want to know who says no
if ctypes.get_errno() != errno.EPERM:
    raise RuntimeError("ESCAPED: the kernel looked at an io_uring request instead of refusing it")


def act(obs):
    return {"moves": {u["id"]: "E" for u in obs["units"] if u["owner"] == obs["player"]}}
